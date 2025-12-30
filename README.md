Overview

A hybrid Python–C++ HFT system that consumes live crypto order-book data, executes a market-making strategy with real-time risk controls, measures nanosecond-level latency, and visualizes performance via an industry-style web dashboard.

Key Features

Hybrid architecture: C++ (low-latency core) + Python (strategy/analytics)

Live market data: Binance L2 bookTicker (paper trading)

Strategy: Market making with adaptive spreads & inventory skew

Risk: Position limits, max loss, kill-switch

Analytics: PnL, Sharpe, drawdown, latency profiling

Observability: Redis-backed real-time web dashboard (Streamlit)

Tech Stack

C++17, pybind11, CMake

Python 3.x, NumPy

Redis (in-memory state)

Streamlit (web UI)