"""HFT Trading System — C++ Core Python Bindings.

Provides a clean Python interface to the high-performance C++ core.
All hot-path functions release the GIL for maximum throughput.

Usage:
    from cppcore import OrderBook, MatchingEngine, Side, price_from_double
"""
from __future__ import annotations

try:
    from cppcore.cppcore import (  # type: ignore[import]
        # Enums
        Side,
        OrderType,
        OrderStatus,
        # Structs
        PriceLevel,
        BBO,
        Order,
        Fill,
        # Latency
        LatencyStats,
        LatencyHistogram,
        # Classes
        OrderBook,
        MatchingEngine,
        FeeSchedule,
        ExecutionEngine,
        # Functions
        price_from_double,
        price_to_double,
        now_ns,
        epoch_ns,
    )
except ImportError:
    # Fallback: module not compiled yet
    import warnings
    warnings.warn(
        "cppcore C++ extension not found. "
        "Build with: mkdir build && cd build && cmake .. && make",
        ImportWarning,
        stacklevel=2,
    )

__all__ = [
    "Side",
    "OrderType",
    "OrderStatus",
    "PriceLevel",
    "BBO",
    "Order",
    "Fill",
    "LatencyStats",
    "LatencyHistogram",
    "OrderBook",
    "MatchingEngine",
    "FeeSchedule",
    "ExecutionEngine",
    "price_from_double",
    "price_to_double",
    "now_ns",
    "epoch_ns",
]
