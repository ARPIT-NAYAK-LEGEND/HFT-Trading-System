# HFT System v2.0 — Architecture Document

## Overview
The HFT System v2.0 is a production-grade, zero-cost (free open-source technologies), high-frequency trading system. It is designed to be ultra-low-latency, highly observable, and fully modular.

## Component Specifications

### 1. C++ Core (`cpp_core/`) — Ultra-Low-Latency Layer
Target: < 10µs tick-to-signal, < 50µs tick-to-order

- **Orderbook**: L2/L3 order book with incremental updates, O(1) BBO access.
- **Matching Engine**: Simulated matching engine with FIFO rules and self-trade prevention.
- **IPC**: Lock-free SPSC (Single-Producer Single-Consumer) ring buffers and shared memory for zero-copy communication.
- **Bindings**: `nanobind` bindings exposing C++ components to Python with 3-5x less overhead than pybind11.

### 2. Python Engine (`python/`) — Orchestration & Logic
- **Orchestration**: Event loop managing the lifecycle of the system.
- **Strategies**: Implementations including Adaptive Market Making, Statistical Arbitrage, and Momentum.
- **Data**: DuckDB-backed historical tick replay, TTL-cached Parquet feature store.
- **Observability**: Built-in Prometheus metrics and structured logging (`structlog`).

### 3. ML/AI Layer (`python/ml/`)
- **L2LOB Predictor**: A hybrid CNN+Transformer architecture to predict short-term price direction based on Order Book snapshots.
- **Spread Optimizer**: LightGBM regression model to dynamically determine optimal spread in bps.
- **RL Agent**: A Proximal Policy Optimization (PPO) agent based on `gymnasium` and `stable-baselines3` for quoting and inventory management.
- **Sentiment Analyzer**: Batched inference using `ProsusAI/finbert` to evaluate financial news sentiment.
- **Model Registry**: A version-controlled store capable of exporting PyTorch models to ONNX for C++ integration.

### 4. Market Research (`python/research/`)
- **Microstructure**: Implements Order Flow Imbalance (OFI), VPIN, queue position estimation, and tick-rule classification.
- **Correlation Engine**: Rolling correlation, Beta, Lead-Lag detection, Granger Causality, and PCA factor decomposition.
- **Signal Lab**: Information Coefficient (IC), Walk-forward Sharpe, turnover, and signal decay analysis.
- **Stat Arb Scanner**: Cointegration (Engle-Granger), OU half-life estimation, and spread z-score scaling.

### 5. Risk Engine (`python/risk/`)
- **Risk Manager**: Real-time position tracking, MTM evaluation, rate-limiting, and drawdown management.
- **Kill Switch**: Hard stops with structured logging (`logger.critical`) based on maximum drawdown or stale data.
- **VaR Engine**: Historical, Parametric, and Monte Carlo Value-at-Risk (VaR), plus Conditional VaR (CVaR).

## Directory Layout
- `cpp_core/`: C++ headers, sources, and tests.
- `python/`: Python modules including engine, ml, research, risk, and strategies.
- `infra/`: Docker files, configs, Grafana dashboards, and Prometheus setup.
- `scripts/`: Bash scripts for data collection, training, and backtesting.
- `tests/`: Pytest test suites.

## Build and Run
- **Build**: `make build`
- **Test**: `make test`
- **Run Live**: `make run`
- **Run Backtest**: `make backtest`
