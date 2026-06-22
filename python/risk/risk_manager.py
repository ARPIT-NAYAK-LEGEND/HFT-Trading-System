"""
Risk Manager — Pre-trade and Post-trade Risk Engine.

Handles position limits, order rate limits, PnL tracking,
and exposure management for live trading and backtesting.
"""
from __future__ import annotations

import time
import logging
from typing import Dict, Any

from python.utils.config import RiskConfig
from python.utils.metrics import get_metrics

logger = logging.getLogger("hft.risk")


class RiskManager:
    """Centralized risk management engine."""
    
    def __init__(self, config: RiskConfig):
        self.config = config
        
        # State
        self.positions: Dict[str, float] = {}
        self.average_entry_prices: Dict[str, float] = {}
        
        self.daily_realized_pnl = 0.0
        self.unrealized_pnl = 0.0
        self.peak_equity = 0.0
        self.current_equity = 0.0
        
        self.order_count_1s = 0
        self.last_order_reset = time.time()
        
        self.metrics = get_metrics()
        self.locked = False

    def update_position(self, symbol: str, fill_qty: float, fill_price: float) -> None:
        """Update position and realized PnL after a fill."""
        if symbol not in self.positions:
            self.positions[symbol] = 0.0
            self.average_entry_prices[symbol] = 0.0
            
        current_pos = self.positions[symbol]
        avg_price = self.average_entry_prices[symbol]
        
        new_pos = current_pos + fill_qty
        
        # Calculate Realized PnL if reducing position or flipping
        if current_pos * fill_qty < 0:  # Opposite directions
            reduce_qty = min(abs(current_pos), abs(fill_qty)) * (1 if fill_qty > 0 else -1)
            realized_pnl = -reduce_qty * (fill_price - avg_price)
            self.daily_realized_pnl += realized_pnl
            
            # If flipped, new avg price is fill price
            if abs(fill_qty) > abs(current_pos):
                self.average_entry_prices[symbol] = fill_price
        else:
            # Increasing position, update average entry price
            if new_pos != 0:
                self.average_entry_prices[symbol] = (current_pos * avg_price + fill_qty * fill_price) / new_pos
                
        self.positions[symbol] = new_pos
        self.metrics.current_position.labels(symbol=symbol).set(new_pos)
        self.metrics.pnl.labels(type='realized').set(self.daily_realized_pnl)

    def update_mtm(self, current_prices: Dict[str, float]) -> None:
        """Update mark-to-market unrealized PnL."""
        unrealized = 0.0
        for symbol, pos in self.positions.items():
            if pos != 0 and symbol in current_prices:
                price = current_prices[symbol]
                avg_entry = self.average_entry_prices[symbol]
                unrealized += pos * (price - avg_entry)
                
        self.unrealized_pnl = unrealized
        self.current_equity = self.daily_realized_pnl + self.unrealized_pnl
        
        if self.current_equity > self.peak_equity:
            self.peak_equity = self.current_equity
            
        self.metrics.pnl.labels(type='unrealized').set(self.unrealized_pnl)

    def get_drawdown(self) -> float:
        """Calculate current absolute drawdown."""
        return self.peak_equity - self.current_equity

    def lock_system(self, reason: str) -> None:
        """Emergency lock."""
        logger.critical(f"RISK MANAGER LOCKING SYSTEM: {reason}")
        self.locked = True

    def check_pre_trade(self, symbol: str, qty: float, price: float) -> bool:
        """
        Comprehensive pre-trade risk check.
        Returns True if allowed, False if rejected.
        """
        if self.locked:
            return False
            
        now = time.time()
        
        # 1. Message Rate Limit
        if now - self.last_order_reset > 1.0:
            self.order_count_1s = 0
            self.last_order_reset = now
            
        if self.order_count_1s >= self.config.order_rate_limit:
            self.metrics.risk_rejections.labels(reason="rate_limit").inc()
            return False
            
        # 2. Position Limit
        current_pos = self.positions.get(symbol, 0.0)
        new_pos = current_pos + qty
        if abs(new_pos) > self.config.max_position:
            # Allow risk-reducing trades even if over limit
            if abs(new_pos) > abs(current_pos):
                self.metrics.risk_rejections.labels(reason="position_limit").inc()
                return False
                
        # 3. Notional Limit
        notional = abs(new_pos * price)
        if notional > self.config.max_notional:
            if abs(new_pos) > abs(current_pos):
                self.metrics.risk_rejections.labels(reason="notional_limit").inc()
                return False
                
        # 4. Daily Loss Limit (Hard stop)
        if self.current_equity < -self.config.daily_loss_limit:
            self.lock_system("Daily loss limit exceeded")
            self.metrics.risk_rejections.labels(reason="daily_loss_limit").inc()
            return False
            
        # 5. Drawdown Limit
        if self.get_drawdown() > self.config.max_drawdown:
            self.lock_system("Maximum drawdown exceeded")
            self.metrics.risk_rejections.labels(reason="max_drawdown").inc()
            return False
            
        # All checks passed
        self.order_count_1s += 1
        return True
