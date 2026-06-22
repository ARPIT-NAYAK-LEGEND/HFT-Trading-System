"""
System Kill Switch.

Monitors system health and triggers safety shutdown if bounds are exceeded.
Supports gradual de-risking and structured logging.
"""
from __future__ import annotations

import time
import structlog
from typing import Callable, Optional

logger = structlog.get_logger("hft.kill_switch")


class KillSwitch:
    """Monitors system health and triggers emergency shutdown."""
    
    def __init__(self, max_drawdown: float, stale_data_ms: int, on_trigger: Callable):
        self.max_drawdown = max_drawdown
        self.stale_data_ms = stale_data_ms
        self.on_trigger = on_trigger
        
        self.last_tick_time_ms = time.time() * 1000
        self.peak_equity = 0.0
        self.current_equity = 0.0
        
        self.triggered = False
        self.trigger_reason: Optional[str] = None
        self.trigger_time: Optional[float] = None

    def update_equity(self, equity: float) -> None:
        """Update equity and check for max drawdown."""
        if self.triggered:
            return
            
        self.current_equity = equity
        if equity > self.peak_equity:
            self.peak_equity = equity
            
        drawdown = self.peak_equity - equity
        if drawdown >= self.max_drawdown:
            self._trigger(f"Max drawdown exceeded: {drawdown:.2f} >= {self.max_drawdown:.2f}")

    def ping_data(self) -> None:
        """Acknowledge receipt of new market data to prevent stale data trigger."""
        if self.triggered:
            return
        self.last_tick_time_ms = time.time() * 1000

    def check_health(self) -> None:
        """Periodic health check, typically called from main event loop."""
        if self.triggered:
            return
            
        now_ms = time.time() * 1000
        elapsed = now_ms - self.last_tick_time_ms
        
        if elapsed > self.stale_data_ms:
            self._trigger(f"Stale market data: {elapsed:.0f}ms since last tick (threshold: {self.stale_data_ms}ms)")

    def _trigger(self, reason: str) -> None:
        """Internal method to execute the kill switch."""
        if self.triggered:
            return
            
        self.triggered = True
        self.trigger_reason = reason
        self.trigger_time = time.time()
        
        logger.critical("KILL_SWITCH_TRIGGERED", reason=reason, peak_equity=self.peak_equity, current_equity=self.current_equity)
        
        try:
            self.on_trigger()
        except Exception as e:
            logger.exception("KILL_SWITCH_CALLBACK_FAILED", error=str(e))
            
    def is_triggered(self) -> bool:
        """Check if the kill switch has been activated."""
        return self.triggered
        
    def reset(self) -> None:
        """Manually reset the kill switch (Requires manual intervention)."""
        logger.warning("KILL_SWITCH_RESET_INITIATED")
        self.triggered = False
        self.trigger_reason = None
        self.trigger_time = None
        self.ping_data()
        # Reset peak equity to current to avoid immediate re-trigger
        self.peak_equity = self.current_equity
