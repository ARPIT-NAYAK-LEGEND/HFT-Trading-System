from __future__ import annotations

from typing import Any, List
from python.strategies.base import StrategyBase
import collections
import numpy as np


class MomentumStrategy(StrategyBase):
    """
    Momentum / scalping strategy using EMA crossover and RSI.

    Signal logic:
    - Bullish: fast EMA > slow EMA AND RSI < 70 (not overbought)
    - Bearish: fast EMA < slow EMA AND RSI > 30 (not oversold)
    - Exit: EMA crosses back or RSI hits extreme

    Regime filter: only trade if volatility is within acceptable range (not too
    high or too low — avoids random walk and gap risk).
    """

    def __init__(self, config: dict[str, Any]):
        super().__init__("momentum", config)
        self.ema_fast: int = config.get("ema_fast", 20)
        self.ema_slow: int = config.get("ema_slow", 100)
        self.rsi_period: int = config.get("rsi_period", 14)
        self.rsi_overbought: float = config.get("rsi_overbought", 70.0)
        self.rsi_oversold: float = config.get("rsi_oversold", 30.0)
        self.vol_min_bps: float = config.get("vol_min_bps", 1.0)
        self.vol_max_bps: float = config.get("vol_max_bps", 200.0)
        self.quote_size: float = config.get("quote_size", 0.01)
        self.min_signal_strength: float = config.get("min_signal_strength", 0.001)

        # Price history
        self.prices: collections.deque[float] = collections.deque(maxlen=max(self.ema_slow, self.rsi_period) * 2)
        self.current_mid: float = 0.0
        self.current_bid: float = 0.0
        self.current_ask: float = 0.0

        # Position state: 0=flat, 1=long, -1=short
        self.position: int = 0

        # EMA state (incremental update)
        self._ema_fast_val: float = 0.0
        self._ema_slow_val: float = 0.0
        self._ema_initialized: bool = False

        # RSI state
        self._gains: collections.deque[float] = collections.deque(maxlen=self.rsi_period)
        self._losses: collections.deque[float] = collections.deque(maxlen=self.rsi_period)
        self._prev_close: float = 0.0

    async def on_tick(self, tick: dict[str, Any]) -> None:
        bid = tick.get("bid_price", 0) / 1e8
        ask = tick.get("ask_price", 0) / 1e8
        if bid <= 0 or ask <= 0:
            return
        self.current_bid = bid
        self.current_ask = ask
        mid = (bid + ask) / 2.0
        self.current_mid = mid
        self.prices.append(mid)

        # Update RSI components
        if self._prev_close > 0:
            change = mid - self._prev_close
            self._gains.append(max(0.0, change))
            self._losses.append(max(0.0, -change))
        self._prev_close = mid

        # Update incremental EMA
        alpha_fast = 2.0 / (self.ema_fast + 1)
        alpha_slow = 2.0 / (self.ema_slow + 1)
        if not self._ema_initialized and len(self.prices) >= self.ema_slow:
            arr = list(self.prices)
            self._ema_fast_val = float(np.mean(arr[-self.ema_fast:]))
            self._ema_slow_val = float(np.mean(arr[-self.ema_slow:]))
            self._ema_initialized = True
        elif self._ema_initialized:
            self._ema_fast_val = alpha_fast * mid + (1 - alpha_fast) * self._ema_fast_val
            self._ema_slow_val = alpha_slow * mid + (1 - alpha_slow) * self._ema_slow_val

    async def on_fill(self, fill: dict[str, Any]) -> None:
        side = fill.get("side", "")
        if side == "BID":
            self.position = 1
        elif side == "ASK":
            self.position = -1

    def _compute_rsi(self) -> float:
        if len(self._gains) < self.rsi_period:
            return 50.0  # Neutral
        avg_gain = np.mean(self._gains)
        avg_loss = np.mean(self._losses)
        if avg_loss == 0:
            return 100.0
        rs = avg_gain / avg_loss
        return 100.0 - (100.0 / (1.0 + rs))

    def _compute_vol_bps(self) -> float:
        """Compute short-term realized volatility in bps."""
        if len(self.prices) < 10:
            return 0.0
        arr = np.array(list(self.prices)[-20:])
        returns = np.diff(np.log(arr))
        return float(np.std(returns)) * 10000.0 * np.sqrt(len(returns))

    def generate_quotes(self) -> List[dict[str, Any]]:
        if not self._ema_initialized or self.current_mid == 0:
            return []

        rsi = self._compute_rsi()
        vol_bps = self._compute_vol_bps()
        ema_cross = self._ema_fast_val - self._ema_slow_val
        signal_strength = abs(ema_cross) / self.current_mid

        # Regime filter: skip if vol is too low (random walk) or too high (gap risk)
        if vol_bps < self.vol_min_bps or vol_bps > self.vol_max_bps:
            return []

        # Signal too weak
        if signal_strength < self.min_signal_strength:
            return []

        quotes: List[dict[str, Any]] = []

        if ema_cross > 0 and rsi < self.rsi_overbought and self.position <= 0:
            # Bullish crossover — go long
            if self.position == -1:
                quotes.append({"side": "BID", "price": self.current_ask, "qty": self.quote_size, "tag": "exit_short"})
            quotes.append({
                "side": "BID",
                "price": self.current_ask,
                "qty": self.quote_size,
                "tag": "entry_long",
                "signal_strength": signal_strength,
                "rsi": rsi,
                "vol_bps": vol_bps,
            })

        elif ema_cross < 0 and rsi > self.rsi_oversold and self.position >= 0:
            # Bearish crossover — go short
            if self.position == 1:
                quotes.append({"side": "ASK", "price": self.current_bid, "qty": self.quote_size, "tag": "exit_long"})
            quotes.append({
                "side": "ASK",
                "price": self.current_bid,
                "qty": self.quote_size,
                "tag": "entry_short",
                "signal_strength": signal_strength,
                "rsi": rsi,
                "vol_bps": vol_bps,
            })

        return quotes

    @property
    def ema_fast(self) -> float:
        return self._ema_fast_val

    @property
    def ema_slow(self) -> float:
        return self._ema_slow_val
