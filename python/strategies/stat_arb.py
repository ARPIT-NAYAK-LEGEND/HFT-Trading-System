from __future__ import annotations

from typing import Any, List, Optional
from python.strategies.base import StrategyBase
import collections
import numpy as np


class StatArb(StrategyBase):
    """
    Cointegration-based pairs trading strategy.

    Entry: When z-score of log spread exceeds threshold.
    Exit: When z-score reverts to mean or hits stop-loss.
    Hedge ratio: Estimated via OLS regression on rolling window.
    """

    def __init__(self, config: dict[str, Any]):
        super().__init__("stat_arb", config)
        self.pair1: str = config.get("pair1", "BTCUSDT")
        self.pair2: str = config.get("pair2", "ETHUSDT")
        self.window: int = config.get("window", 1000)
        self.z_score_entry: float = config.get("z_score_threshold", 2.0)
        self.z_score_exit: float = config.get("z_score_exit", 0.5)
        self.z_score_stop: float = config.get("z_score_stop", 4.0)
        self.quote_size: float = config.get("quote_size", 0.01)

        self.prices1: collections.deque[float] = collections.deque(maxlen=self.window)
        self.prices2: collections.deque[float] = collections.deque(maxlen=self.window)
        self.mid_prices: dict[str, float] = {}

        # Position state: 0=flat, 1=long spread (long p1/short p2), -1=short spread
        self.current_position: int = 0
        self.entry_z_score: float = 0.0

        # Cached regression state
        self._hedge_ratio: float = 1.0
        self._spread_mean: float = 0.0
        self._spread_std: float = 1.0
        self._last_z: float = 0.0

    async def on_tick(self, tick: dict[str, Any]) -> None:
        symbol = tick.get("symbol", "")
        bid = tick.get("bid_price", 0) / 1e8
        ask = tick.get("ask_price", 0) / 1e8
        if bid > 0 and ask > 0:
            mid = (bid + ask) / 2.0
            self.mid_prices[symbol] = mid
            if symbol == self.pair1:
                self.prices1.append(mid)
            elif symbol == self.pair2:
                self.prices2.append(mid)

    async def on_fill(self, fill: dict[str, Any]) -> None:
        side = fill.get("side", "")
        qty = fill.get("qty", 0) / 1e8
        # Track position via fills
        if fill.get("symbol") == self.pair1:
            delta = qty if side == "BID" else -qty
            # position 1 represents long spread = long p1, short p2
            self.current_position = 1 if delta > 0 else -1 if delta < 0 else 0

    def _compute_spread_stats(self) -> Optional[tuple[float, float, float, float]]:
        """Compute OLS hedge ratio, spread, z-score. Returns None if insufficient data."""
        if len(self.prices1) < self.window or len(self.prices2) < self.window:
            return None

        p1 = np.array(self.prices1, dtype=np.float64)
        p2 = np.array(self.prices2, dtype=np.float64)

        # Log prices
        log_p1 = np.log(p1)
        log_p2 = np.log(p2)

        # OLS hedge ratio: log_p1 = beta * log_p2 + alpha
        cov_matrix = np.cov(log_p1, log_p2)
        if cov_matrix[1, 1] == 0:
            return None
        hedge_ratio = cov_matrix[0, 1] / cov_matrix[1, 1]

        # Spread = log_p1 - hedge_ratio * log_p2
        spread = log_p1 - hedge_ratio * log_p2
        mean = np.mean(spread)
        std = np.std(spread)

        if std < 1e-10:
            return None

        z_score = (spread[-1] - mean) / std
        return hedge_ratio, mean, std, z_score

    def generate_quotes(self) -> List[dict[str, Any]]:
        result = self._compute_spread_stats()
        if result is None:
            return []

        hedge_ratio, mean, std, z_score = result
        self._hedge_ratio = hedge_ratio
        self._spread_mean = mean
        self._spread_std = std
        self._last_z = z_score

        mid1 = self.mid_prices.get(self.pair1, 0.0)
        mid2 = self.mid_prices.get(self.pair2, 0.0)
        if mid1 == 0.0 or mid2 == 0.0:
            return []

        quotes: List[dict[str, Any]] = []

        # ── Entry signals ──────────────────────────────────────────
        if abs(z_score) >= self.z_score_stop:
            # Emergency exit — stop loss on existing position
            if self.current_position != 0:
                quotes.extend(self._exit_orders(mid1, mid2, hedge_ratio))
            return quotes

        if z_score > self.z_score_entry and self.current_position <= 0:
            # Spread too high → short spread: sell p1, buy p2
            if self.current_position == -1:
                quotes.extend(self._exit_orders(mid1, mid2, hedge_ratio))
            quotes.extend([
                {"symbol": self.pair1, "side": "ASK", "price": mid1, "qty": self.quote_size},
                {"symbol": self.pair2, "side": "BID", "price": mid2, "qty": self.quote_size * hedge_ratio},
            ])

        elif z_score < -self.z_score_entry and self.current_position >= 0:
            # Spread too low → long spread: buy p1, sell p2
            if self.current_position == 1:
                quotes.extend(self._exit_orders(mid1, mid2, hedge_ratio))
            quotes.extend([
                {"symbol": self.pair1, "side": "BID", "price": mid1, "qty": self.quote_size},
                {"symbol": self.pair2, "side": "ASK", "price": mid2, "qty": self.quote_size * hedge_ratio},
            ])

        # ── Exit signals ───────────────────────────────────────────
        elif abs(z_score) <= self.z_score_exit and self.current_position != 0:
            quotes.extend(self._exit_orders(mid1, mid2, hedge_ratio))

        return quotes

    def _exit_orders(self, mid1: float, mid2: float, hedge_ratio: float) -> List[dict[str, Any]]:
        """Generate exit orders to flatten the spread position."""
        if self.current_position == 1:
            # Long spread → sell p1, buy p2
            return [
                {"symbol": self.pair1, "side": "ASK", "price": mid1, "qty": self.quote_size},
                {"symbol": self.pair2, "side": "BID", "price": mid2, "qty": self.quote_size * hedge_ratio},
            ]
        elif self.current_position == -1:
            # Short spread → buy p1, sell p2
            return [
                {"symbol": self.pair1, "side": "BID", "price": mid1, "qty": self.quote_size},
                {"symbol": self.pair2, "side": "ASK", "price": mid2, "qty": self.quote_size * hedge_ratio},
            ]
        return []

    @property
    def last_z_score(self) -> float:
        return self._last_z

    @property
    def hedge_ratio(self) -> float:
        return self._hedge_ratio
