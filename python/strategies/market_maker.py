from __future__ import annotations

from typing import Any, List, Optional
from python.strategies.base import StrategyBase
import collections
import numpy as np


class AdaptiveMarketMaker(StrategyBase):
    """
    Adaptive market-making strategy with:
    - Volatility-adjusted spread (Garman-Klass estimator on rolling returns)
    - Inventory skew to discourage one-sided accumulation
    - Quote refresh on stale prices
    - Optional spread optimizer (LightGBM) integration
    - Avellaneda-Stoikov style reservation price
    """

    def __init__(self, config: dict[str, Any]):
        super().__init__("adaptive_market_maker", config)
        # Spread parameters
        self.base_spread_bps: float = config.get("base_spread_bps", 5.0)
        self.min_spread_bps: float = config.get("min_spread_bps", 1.0)
        self.max_spread_bps: float = config.get("max_spread_bps", 50.0)
        self.volatility_window: int = config.get("volatility_window", 100)
        self.vol_multiplier: float = config.get("vol_multiplier", 2.0)

        # Inventory
        self.inventory_limit: float = config.get("inventory_limit", 0.5)
        self.skew_factor: float = config.get("skew_factor", 0.1)
        self.quote_size: float = config.get("quote_size", 0.01)

        # Risk aversion (Avellaneda-Stoikov gamma)
        self.gamma: float = config.get("gamma", 0.1)

        # Quote refresh
        self.quote_ttl_ticks: int = config.get("quote_ttl_ticks", 10)

        # Internal state
        self.current_inventory: float = 0.0
        self.current_mid_price: float = 0.0
        self.bid_price: float = 0.0
        self.ask_price: float = 0.0
        self.mid_returns: collections.deque[float] = collections.deque(maxlen=self.volatility_window)
        self._last_mid: float = 0.0
        self._ticks_since_quote: int = 0
        self._realized_vol: float = 0.0

        # Optional spread optimizer
        self._spread_optimizer: Optional[Any] = None

    def set_spread_optimizer(self, optimizer: Any) -> None:
        """Inject a trained SpreadOptimizer for ML-driven spread prediction."""
        self._spread_optimizer = optimizer

    async def on_tick(self, tick: dict[str, Any]) -> None:
        bid = tick.get("bid_price", 0) / 1e8
        ask = tick.get("ask_price", 0) / 1e8
        if bid <= 0 or ask <= 0:
            return

        mid = (bid + ask) / 2.0
        self.bid_price = bid
        self.ask_price = ask

        # Accumulate log returns for realized vol
        if self._last_mid > 0:
            ret = np.log(mid / self._last_mid)
            self.mid_returns.append(ret)
        self._last_mid = mid
        self.current_mid_price = mid
        self._ticks_since_quote += 1

        # Update realized vol
        if len(self.mid_returns) >= 2:
            self._realized_vol = float(np.std(self.mid_returns)) * np.sqrt(252 * 24 * 3600)

    async def on_fill(self, fill: dict[str, Any]) -> None:
        side = fill.get("side", "")
        qty = fill.get("qty", 0) / 1e8
        if side == "BID":
            self.current_inventory += qty
        elif side == "ASK":
            self.current_inventory -= qty

    def _compute_spread_bps(self) -> float:
        """Compute spread in bps: base + volatility premium, clamped to limits."""
        # Try ML optimizer first
        if self._spread_optimizer is not None and len(self.mid_returns) >= 10:
            features = np.array([
                self._realized_vol,
                self.current_inventory / max(self.inventory_limit, 1e-9),
                float(np.mean(self.mid_returns[-10:])),
                float(np.std(self.mid_returns[-10:])),
            ], dtype=np.float32)
            return float(self._spread_optimizer.predict_optimal_spread(features))

        # Avellaneda-Stoikov spread: sigma^2 * gamma * T + 2/gamma * ln(1 + gamma/kappa)
        # Simplified: base_spread + vol_premium
        vol_premium = self._realized_vol * self.vol_multiplier * 10000.0  # convert to bps
        spread = self.base_spread_bps + vol_premium
        return float(np.clip(spread, self.min_spread_bps, self.max_spread_bps))

    def _reservation_price(self) -> float:
        """Avellaneda-Stoikov reservation price adjusted for inventory risk."""
        if self.current_mid_price == 0:
            return 0.0
        # q * gamma * sigma^2 * T
        inventory_ratio = self.current_inventory / max(self.inventory_limit, 1e-9)
        adjustment = inventory_ratio * self.gamma * (self._realized_vol ** 2) * self.current_mid_price
        return self.current_mid_price - adjustment

    def generate_quotes(self) -> List[dict[str, Any]]:
        if self.current_mid_price == 0.0:
            return []

        # Only refresh quotes when TTL exceeded
        if self._ticks_since_quote < self.quote_ttl_ticks:
            return []
        self._ticks_since_quote = 0

        spread_bps = self._compute_spread_bps()
        half_spread = self.current_mid_price * spread_bps / 20000.0  # half spread in price units

        # Reservation price accounts for inventory risk
        reservation = self._reservation_price()

        # Inventory skew shifts both quotes to offload inventory
        inventory_ratio = self.current_inventory / max(self.inventory_limit, 1e-9)
        skew = inventory_ratio * self.skew_factor * self.current_mid_price

        bid = reservation - half_spread - skew
        ask = reservation + half_spread - skew

        # Sanity check: bid < ask
        if bid >= ask or bid <= 0:
            return []

        return [
            {
                "side": "BID",
                "price": round(bid, 8),
                "qty": self.quote_size,
                "spread_bps": spread_bps,
                "inventory": self.current_inventory,
            },
            {
                "side": "ASK",
                "price": round(ask, 8),
                "qty": self.quote_size,
                "spread_bps": spread_bps,
                "inventory": self.current_inventory,
            },
        ]

    @property
    def realized_vol(self) -> float:
        return self._realized_vol

    @property
    def current_spread_bps(self) -> float:
        return self._compute_spread_bps()
