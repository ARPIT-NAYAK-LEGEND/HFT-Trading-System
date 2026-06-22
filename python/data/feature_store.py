"""
Feature Store — TTL-cached, Parquet-backed feature persistence layer.

Provides schema validation, in-memory LRU cache with TTL expiry,
disk-backed Parquet storage, and atomic writes.
"""
from __future__ import annotations

import time
import logging
import hashlib
from pathlib import Path
from dataclasses import dataclass, field
from typing import Any

import pyarrow as pa
import pyarrow.parquet as pq
import pandas as pd
import numpy as np

logger = logging.getLogger(__name__)


@dataclass
class FeatureSchema:
    """Schema definition for feature validation."""
    required_columns: list[str]
    dtypes: dict[str, str] = field(default_factory=dict)
    min_rows: int = 1

    def validate(self, df: pd.DataFrame) -> list[str]:
        """Validate a DataFrame against this schema. Returns list of errors."""
        errors = []

        for col in self.required_columns:
            if col not in df.columns:
                errors.append(f"Missing required column: {col}")

        for col, expected_dtype in self.dtypes.items():
            if col in df.columns:
                actual = str(df[col].dtype)
                if expected_dtype not in actual:
                    errors.append(
                        f"Column '{col}' has dtype '{actual}', expected '{expected_dtype}'"
                    )

        if len(df) < self.min_rows:
            errors.append(
                f"DataFrame has {len(df)} rows, minimum is {self.min_rows}"
            )

        return errors


# ─── Default Schemas ──────────────────────────────────────────────
LOB_FEATURE_SCHEMA = FeatureSchema(
    required_columns=[
        "timestamp", "bid_price", "ask_price", "bid_qty", "ask_qty",
    ],
    dtypes={"timestamp": "int"},
)

SIGNAL_FEATURE_SCHEMA = FeatureSchema(
    required_columns=[
        "timestamp", "ofi", "imbalance", "microprice_dev", "spread_bps",
    ],
)


@dataclass
class _CacheEntry:
    """Internal cache entry with TTL tracking."""
    df: pd.DataFrame
    created_at: float
    ttl_seconds: float
    access_count: int = 0

    @property
    def is_expired(self) -> bool:
        return time.monotonic() - self.created_at > self.ttl_seconds


class FeatureStore:
    """
    Production feature store with TTL cache, Parquet persistence,
    and schema validation.

    Features:
    - In-memory LRU cache with configurable TTL
    - Parquet-backed disk persistence
    - Atomic writes (write-to-temp, then rename)
    - Schema validation on save
    - Feature versioning via content hash
    """

    def __init__(
        self,
        cache_path: str | Path,
        default_ttl_seconds: float = 300.0,  # 5 minutes
        max_cache_entries: int = 100,
    ):
        self.cache_path = Path(cache_path)
        self.cache_path.mkdir(parents=True, exist_ok=True)
        self.default_ttl_seconds = default_ttl_seconds
        self.max_cache_entries = max_cache_entries
        self._cache: dict[str, _CacheEntry] = {}

    @staticmethod
    def _cache_key(symbol: str, feature_set: str, date: str) -> str:
        return f"{symbol}__{feature_set}__{date}"

    def _file_path(self, symbol: str, feature_set: str, date: str) -> Path:
        """Partitioned file path: cache_path / feature_set / symbol_date.parquet"""
        subdir = self.cache_path / feature_set
        subdir.mkdir(parents=True, exist_ok=True)
        return subdir / f"{symbol}_{date}.parquet"

    def _evict_expired(self) -> int:
        """Evict expired cache entries. Returns count of evicted."""
        expired_keys = [k for k, v in self._cache.items() if v.is_expired]
        for k in expired_keys:
            del self._cache[k]
        return len(expired_keys)

    def _evict_lru(self) -> None:
        """Evict least-recently-used entries if cache is over capacity."""
        while len(self._cache) >= self.max_cache_entries:
            lru_key = min(
                self._cache, key=lambda k: self._cache[k].access_count
            )
            del self._cache[lru_key]

    @staticmethod
    def compute_feature_hash(df: pd.DataFrame) -> str:
        """Content hash for feature versioning."""
        content = pd.util.hash_pandas_object(df).values.tobytes()
        return hashlib.md5(content).hexdigest()[:12]

    def save_features(
        self,
        symbol: str,
        feature_set: str,
        date: str,
        df: pd.DataFrame,
        schema: FeatureSchema | None = None,
        ttl_seconds: float | None = None,
    ) -> str:
        """
        Save computed features to disk and cache.

        Args:
            symbol: Trading symbol (e.g., "BTCUSDT").
            feature_set: Feature group name (e.g., "lob", "signals").
            date: Date partition (YYYY-MM-DD).
            df: Feature DataFrame.
            schema: Optional schema to validate against.
            ttl_seconds: Cache TTL override.

        Returns:
            Content hash of the saved features.

        Raises:
            ValueError: If schema validation fails.
        """
        # ── Schema validation ─────────────────────────────────────
        if schema is not None:
            errors = schema.validate(df)
            if errors:
                raise ValueError(
                    f"Feature validation failed: {'; '.join(errors)}"
                )

        # ── Compute hash ──────────────────────────────────────────
        content_hash = self.compute_feature_hash(df)

        # ── Write to disk (atomic) ────────────────────────────────
        file_path = self._file_path(symbol, feature_set, date)
        tmp_path = file_path.with_suffix(".parquet.tmp")

        table = pa.Table.from_pandas(df)
        metadata = {
            b"feature_set": feature_set.encode(),
            b"symbol": symbol.encode(),
            b"date": date.encode(),
            b"content_hash": content_hash.encode(),
            b"created_at": str(time.time()).encode(),
        }
        table = table.replace_schema_metadata({
            **{k: v for k, v in (table.schema.metadata or {}).items()},
            **metadata,
        })
        pq.write_table(table, tmp_path, compression="zstd")
        tmp_path.rename(file_path)

        # ── Update cache ──────────────────────────────────────────
        self._evict_expired()
        self._evict_lru()

        cache_key = self._cache_key(symbol, feature_set, date)
        ttl = ttl_seconds if ttl_seconds is not None else self.default_ttl_seconds
        self._cache[cache_key] = _CacheEntry(
            df=df.copy(), created_at=time.monotonic(), ttl_seconds=ttl
        )

        logger.debug(
            "Saved features: %s/%s/%s (hash=%s, rows=%d)",
            feature_set, symbol, date, content_hash, len(df),
        )
        return content_hash

    def load_features(
        self,
        symbol: str,
        feature_set: str,
        date: str,
    ) -> pd.DataFrame | None:
        """
        Load features from cache or disk.

        Returns None if not found.
        """
        cache_key = self._cache_key(symbol, feature_set, date)

        # ── Check cache ───────────────────────────────────────────
        if cache_key in self._cache:
            entry = self._cache[cache_key]
            if not entry.is_expired:
                entry.access_count += 1
                return entry.df.copy()
            else:
                del self._cache[cache_key]

        # ── Load from disk ────────────────────────────────────────
        file_path = self._file_path(symbol, feature_set, date)
        if not file_path.exists():
            return None

        table = pq.read_table(file_path)
        df = table.to_pandas()

        # Populate cache
        self._evict_lru()
        self._cache[cache_key] = _CacheEntry(
            df=df.copy(),
            created_at=time.monotonic(),
            ttl_seconds=self.default_ttl_seconds,
        )

        return df

    def list_features(
        self, feature_set: str | None = None
    ) -> list[dict[str, str]]:
        """List all available feature files."""
        results = []
        search_dirs = (
            [self.cache_path / feature_set]
            if feature_set
            else [d for d in self.cache_path.iterdir() if d.is_dir()]
        )

        for d in search_dirs:
            if not d.exists():
                continue
            for f in d.glob("*.parquet"):
                parts = f.stem.split("_", 1)
                if len(parts) == 2:
                    results.append({
                        "feature_set": d.name,
                        "symbol": parts[0],
                        "date": parts[1],
                        "size_bytes": f.stat().st_size,
                    })

        return results

    def delete_features(
        self, symbol: str, feature_set: str, date: str
    ) -> bool:
        """Delete features from disk and cache."""
        cache_key = self._cache_key(symbol, feature_set, date)
        self._cache.pop(cache_key, None)

        file_path = self._file_path(symbol, feature_set, date)
        if file_path.exists():
            file_path.unlink()
            return True
        return False

    def clear_cache(self) -> int:
        """Clear in-memory cache. Returns count of evicted entries."""
        count = len(self._cache)
        self._cache.clear()
        return count

    @property
    def cache_stats(self) -> dict[str, Any]:
        """Return cache statistics."""
        return {
            "entries": len(self._cache),
            "max_entries": self.max_cache_entries,
            "expired": sum(1 for v in self._cache.values() if v.is_expired),
            "total_access_count": sum(
                v.access_count for v in self._cache.values()
            ),
        }
