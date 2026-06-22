from __future__ import annotations

import asyncio
import logging
import time
from dataclasses import dataclass, field
from typing import Any, Callable, Dict, List, Optional

logger = logging.getLogger(__name__)


@dataclass
class BacktestStats:
    """Accumulated backtest performance metrics."""
    total_ticks: int = 0
    total_fills: int = 0
    total_orders: int = 0
    realized_pnl: float = 0.0
    unrealized_pnl: float = 0.0
    max_drawdown: float = 0.0
    peak_equity: float = 0.0
    start_ts: float = field(default_factory=time.time)
    end_ts: float = 0.0
    fill_prices: List[float] = field(default_factory=list)
    fill_sides: List[str] = field(default_factory=list)
    pnl_series: List[float] = field(default_factory=list)

    @property
    def sharpe_ratio(self) -> float:
        import numpy as np
        if len(self.pnl_series) < 2:
            return 0.0
        returns = np.diff(self.pnl_series)
        if returns.std() == 0:
            return 0.0
        return float(returns.mean() / returns.std() * np.sqrt(252 * 24 * 3600))

    @property
    def elapsed_seconds(self) -> float:
        return (self.end_ts or time.time()) - self.start_ts

    def summary(self) -> Dict[str, Any]:
        return {
            "total_ticks": self.total_ticks,
            "total_fills": self.total_fills,
            "total_orders": self.total_orders,
            "realized_pnl": round(self.realized_pnl, 6),
            "unrealized_pnl": round(self.unrealized_pnl, 6),
            "max_drawdown": round(self.max_drawdown, 6),
            "sharpe_ratio": round(self.sharpe_ratio, 4),
            "elapsed_seconds": round(self.elapsed_seconds, 2),
        }


class BacktestEngine:
    """
    Full event-driven backtest engine.

    Pipeline per tick:
      1. Replay engine emits tick dict
      2. Update order book (C++ or Python fallback)
      3. Feed tick to strategy → get quote list
      4. Pre-trade risk check on each quote
      5. Simulate fill (at market mid ± half-spread)
      6. Update PnL, positions, drawdown tracking
      7. Call registered callbacks
    """

    def __init__(
        self,
        data_path: str,
        speed_multiplier: float = 0.0,
        fee_rate_bps: float = 3.0,
        slippage_bps: float = 1.0,
    ):
        from python.data.replay_engine import ReplayEngine
        self.replay = ReplayEngine(data_path, speed_multiplier)
        self.fee_rate_bps = fee_rate_bps
        self.slippage_bps = slippage_bps

        self.stats = BacktestStats()
        self._strategy: Optional[Any] = None
        self._risk_manager: Optional[Any] = None
        self._tick_callbacks: List[Callable] = []
        self._fill_callbacks: List[Callable] = []

        # Simple position book: symbol → qty (positive = long)
        self._positions: Dict[str, float] = {}
        self._avg_entry: Dict[str, float] = {}

    def set_strategy(self, strategy: Any) -> None:
        self._strategy = strategy

    def set_risk_manager(self, risk_manager: Any) -> None:
        self._risk_manager = risk_manager

    def register_tick_callback(self, cb: Callable) -> None:
        self._tick_callbacks.append(cb)

    def register_fill_callback(self, cb: Callable) -> None:
        self._fill_callbacks.append(cb)

    async def _on_tick(self, tick: Dict[str, Any]) -> None:
        self.stats.total_ticks += 1

        # Feed to strategy
        if self._strategy:
            await self._strategy.on_tick(tick)

        # Get quotes
        if self._strategy:
            quotes = self._strategy.generate_quotes()
            for quote in quotes:
                await self._process_quote(quote, tick)

        # Notify external callbacks
        for cb in self._tick_callbacks:
            await cb(tick) if asyncio.iscoroutinefunction(cb) else cb(tick)

    async def _process_quote(self, quote: Dict[str, Any], tick: Dict[str, Any]) -> None:
        """Simulate fill for a strategy quote against the current tick."""
        symbol = quote.get("symbol", tick.get("symbol", ""))
        side = quote.get("side", "")
        qty = quote.get("qty", 0.0)
        price = quote.get("price", 0.0)

        if not symbol or not side or qty <= 0 or price <= 0:
            return

        # Pre-trade risk check
        if self._risk_manager:
            if not self._risk_manager.check_pre_trade(symbol, qty, price):
                logger.debug("Risk rejected: %s %s %f @ %f", symbol, side, qty, price)
                return

        self.stats.total_orders += 1

        # Simulate market fill with slippage
        mid = (tick.get("bid_price", 0) + tick.get("ask_price", 0)) / 2e8
        if mid <= 0:
            return

        slippage = mid * self.slippage_bps / 10000.0
        if side == "BID":
            fill_price = price + slippage
        else:
            fill_price = price - slippage

        # Fee
        fee = fill_price * qty * self.fee_rate_bps / 10000.0

        # Update position
        pos = self._positions.get(symbol, 0.0)
        avg = self._avg_entry.get(symbol, fill_price)

        if side == "BID":
            # Buy: update average entry
            new_qty = pos + qty
            if new_qty != 0:
                self._avg_entry[symbol] = (avg * pos + fill_price * qty) / new_qty
            self._positions[symbol] = new_qty
            pnl_change = 0.0
        else:
            # Sell: realize PnL on closed portion
            closed = min(abs(qty), abs(pos)) if pos > 0 else qty
            pnl_change = (fill_price - avg) * closed - fee
            self._positions[symbol] = pos - qty

        self.stats.realized_pnl += pnl_change - fee
        self.stats.total_fills += 1
        self.stats.fill_prices.append(fill_price)
        self.stats.fill_sides.append(side)
        self.stats.pnl_series.append(self.stats.realized_pnl)

        # Drawdown tracking
        equity = self.stats.realized_pnl
        if equity > self.stats.peak_equity:
            self.stats.peak_equity = equity
        drawdown = self.stats.peak_equity - equity
        if drawdown > self.stats.max_drawdown:
            self.stats.max_drawdown = drawdown

        # Propagate fill to strategy and callbacks
        fill_event = {
            "symbol": symbol,
            "side": side,
            "price": fill_price,
            "qty": int(qty * 1e8),
            "fee": fee,
            "realized_pnl": pnl_change - fee,
            "timestamp": tick.get("timestamp", 0),
        }

        if self._strategy:
            await self._strategy.on_fill(fill_event)
        for cb in self._fill_callbacks:
            await cb(fill_event) if asyncio.iscoroutinefunction(cb) else cb(fill_event)

        logger.debug(
            "FILL %s %s %.6f @ %.2f | PnL: %.4f",
            symbol, side, qty, fill_price, self.stats.realized_pnl,
        )

    async def run(self, symbol: str, date: str) -> BacktestStats:
        """Run backtest for a symbol on a given date. Returns performance stats."""
        logger.info("Starting backtest: %s %s", symbol, date)
        self.stats = BacktestStats()

        try:
            await self.replay.run(symbol, date, self._on_tick)
        except Exception as exc:
            logger.error("Backtest error: %s", exc, exc_info=True)

        self.stats.end_ts = time.time()
        summary = self.stats.summary()
        logger.info("Backtest complete: %s", summary)
        return self.stats
