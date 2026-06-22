"""
Replay Engine — DuckDB-backed historical tick replayer with realistic timing.

Supports Parquet-based data ingestion, multi-symbol filtering,
speed-multiplied replay, and summary statistics output.
"""
from __future__ import annotations

import asyncio
import time
import logging
from pathlib import Path
from dataclasses import dataclass, field
from typing import Callable, Any, Awaitable

import pyarrow.parquet as pq
import pandas as pd

try:
    import duckdb
    HAS_DUCKDB = True
except ImportError:
    HAS_DUCKDB = False

logger = logging.getLogger(__name__)


@dataclass
class ReplayStats:
    """Summary statistics from a replay run."""
    ticks_replayed: int = 0
    start_time_ns: int = 0
    end_time_ns: int = 0
    wall_clock_seconds: float = 0.0
    symbols: list[str] = field(default_factory=list)
    date_range: tuple[str, str] = ("", "")

    @property
    def ticks_per_second(self) -> float:
        if self.wall_clock_seconds == 0:
            return 0.0
        return self.ticks_replayed / self.wall_clock_seconds

    def __repr__(self) -> str:
        return (
            f"ReplayStats(ticks={self.ticks_replayed}, "
            f"wall_clock={self.wall_clock_seconds:.2f}s, "
            f"throughput={self.ticks_per_second:.0f} ticks/s, "
            f"symbols={self.symbols})"
        )


class ReplayEngine:
    """
    Historical replay engine with realistic timing.

    Features:
    - DuckDB-accelerated Parquet scanning when available
    - Timestamp-ordered cross-symbol replay
    - Configurable speed multiplier (0 = max speed)
    - Callback-driven architecture for downstream consumers
    - Summary statistics on completion
    """

    def __init__(
        self,
        data_path: str | Path,
        speed_multiplier: float = 1.0,
        use_duckdb: bool = True,
    ):
        self.data_path = Path(data_path)
        self.speed_multiplier = speed_multiplier
        self.use_duckdb = use_duckdb and HAS_DUCKDB
        self._stopped = False

    def stop(self) -> None:
        """Signal the replay to stop early."""
        self._stopped = True

    def _scan_available_dates(self, symbol: str | None = None) -> list[str]:
        """Discover available dates from the partition structure."""
        dates = []
        for p in sorted(self.data_path.iterdir()):
            if p.is_dir() and p.name.startswith("date="):
                date_str = p.name.replace("date=", "")
                if symbol:
                    parquet_file = p / f"{symbol}.parquet"
                    if parquet_file.exists():
                        dates.append(date_str)
                else:
                    dates.append(date_str)
        return dates

    def _load_dataframe_duckdb(
        self,
        symbols: list[str],
        start_date: str,
        end_date: str,
    ) -> pd.DataFrame:
        """Load and merge data using DuckDB for speed."""
        con = duckdb.connect(":memory:")
        frames = []

        for symbol in symbols:
            glob_pattern = str(self.data_path / "date=*" / f"{symbol}.parquet")
            query = f"""
                SELECT *, '{symbol}' AS symbol
                FROM read_parquet('{glob_pattern}', hive_partitioning=1)
                WHERE date >= '{start_date}' AND date <= '{end_date}'
                ORDER BY timestamp ASC
            """
            try:
                df = con.execute(query).fetchdf()
                if not df.empty:
                    frames.append(df)
            except Exception as e:
                logger.warning("DuckDB scan failed for %s: %s", symbol, e)

        con.close()

        if not frames:
            return pd.DataFrame()

        combined = pd.concat(frames, ignore_index=True)
        return combined.sort_values("timestamp").reset_index(drop=True)

    def _load_dataframe_pyarrow(
        self,
        symbols: list[str],
        start_date: str,
        end_date: str,
    ) -> pd.DataFrame:
        """Fallback loader using PyArrow directly."""
        frames = []

        for date_dir in sorted(self.data_path.iterdir()):
            if not date_dir.is_dir() or not date_dir.name.startswith("date="):
                continue

            date_str = date_dir.name.replace("date=", "")
            if date_str < start_date or date_str > end_date:
                continue

            for symbol in symbols:
                parquet_file = date_dir / f"{symbol}.parquet"
                if not parquet_file.exists():
                    continue

                table = pq.read_table(parquet_file)
                df = table.to_pandas()
                df["symbol"] = symbol
                df["date"] = date_str
                frames.append(df)

        if not frames:
            return pd.DataFrame()

        combined = pd.concat(frames, ignore_index=True)
        return combined.sort_values("timestamp").reset_index(drop=True)

    async def run(
        self,
        symbols: str | list[str],
        start_date: str,
        end_date: str | None = None,
        on_tick: Callable[[dict[str, Any]], Awaitable[None]] | None = None,
    ) -> ReplayStats:
        """
        Replay historical ticks with realistic timing.

        Args:
            symbols: Single symbol or list of symbols to replay.
            start_date: Start date (YYYY-MM-DD).
            end_date: End date (YYYY-MM-DD). Defaults to start_date.
            on_tick: Async callback invoked for each tick.

        Returns:
            ReplayStats with summary information.
        """
        if isinstance(symbols, str):
            symbols = [symbols]
        if end_date is None:
            end_date = start_date

        self._stopped = False
        stats = ReplayStats(symbols=symbols, date_range=(start_date, end_date))

        # ── Load data ─────────────────────────────────────────────
        logger.info(
            "Loading replay data: symbols=%s, range=[%s, %s]",
            symbols, start_date, end_date,
        )
        if self.use_duckdb:
            df = self._load_dataframe_duckdb(symbols, start_date, end_date)
        else:
            df = self._load_dataframe_pyarrow(symbols, start_date, end_date)

        if df.empty:
            logger.warning("No data found for replay")
            return stats

        # ── Replay loop ───────────────────────────────────────────
        wall_start = time.monotonic()
        last_ts: int | None = None

        for idx in range(len(df)):
            if self._stopped:
                logger.info("Replay stopped early at tick %d/%d", idx, len(df))
                break

            row = df.iloc[idx]
            current_ts = int(row["timestamp"])

            # Realistic timing
            if self.speed_multiplier > 0 and last_ts is not None:
                dt_ns = current_ts - last_ts
                if dt_ns > 0:
                    sleep_s = (dt_ns / 1e9) / self.speed_multiplier
                    if sleep_s > 0.0005:  # Only sleep if > 0.5ms
                        await asyncio.sleep(sleep_s)

            last_ts = current_ts

            # Dispatch tick
            if on_tick is not None:
                tick = row.to_dict()
                await on_tick(tick)

            stats.ticks_replayed += 1

            # Update time bounds
            if stats.start_time_ns == 0:
                stats.start_time_ns = current_ts
            stats.end_time_ns = current_ts

        stats.wall_clock_seconds = time.monotonic() - wall_start
        logger.info("Replay complete: %s", stats)
        return stats


class SyncReplayEngine:
    """
    Synchronous replay engine for backtesting without async overhead.
    Yields ticks directly — designed for maximum throughput.
    """

    def __init__(self, data_path: str | Path):
        self.data_path = Path(data_path)

    def replay(
        self,
        symbols: str | list[str],
        start_date: str,
        end_date: str | None = None,
    ):
        """
        Generator that yields ticks in timestamp order.

        Yields:
            dict with tick data including 'symbol' key.
        """
        if isinstance(symbols, str):
            symbols = [symbols]
        if end_date is None:
            end_date = start_date

        frames = []
        for date_dir in sorted(self.data_path.iterdir()):
            if not date_dir.is_dir() or not date_dir.name.startswith("date="):
                continue
            date_str = date_dir.name.replace("date=", "")
            if date_str < start_date or date_str > end_date:
                continue

            for symbol in symbols:
                parquet_file = date_dir / f"{symbol}.parquet"
                if not parquet_file.exists():
                    continue
                table = pq.read_table(parquet_file)
                df = table.to_pandas()
                df["symbol"] = symbol
                frames.append(df)

        if not frames:
            return

        combined = pd.concat(frames, ignore_index=True)
        combined = combined.sort_values("timestamp").reset_index(drop=True)

        for idx in range(len(combined)):
            yield combined.iloc[idx].to_dict()
