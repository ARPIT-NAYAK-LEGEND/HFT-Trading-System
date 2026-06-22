# HFT Trading System v2.0

> **A production-grade, ultra-low-latency High-Frequency Trading (HFT) infrastructure engineered for cryptocurrency market making and statistical arbitrage.**

HFT System v2.0 is a complete, ground-up rebuild of our proprietary trading architecture. It implements a hybrid **C++20 / Python 3.11** topology—leveraging C++ for deterministic, microsecond-latency execution paths and lock-free memory management, while utilizing Python for advanced machine learning orchestration, quantitative research, and rapid strategy iteration.

---

## 🏛️ Core Architecture & Topology

The system is strictly partitioned into a **Fast Path** (latency-sensitive) and a **Slow Path** (analytics and ML inference), bridged via zero-copy inter-process communication (IPC).

```mermaid
graph TD
    subgraph Fast Path - C++20 Core
        GW[Exchange Gateways WS/FIX] -->|Zero-Copy| RB[SPSC Ring Buffer]
        RB --> OB[L2/L3 Orderbook]
        OB --> ME[Matching Engine]
        ME -->|O 1| OM[Order Manager]
    end

    subgraph Slow Path - Python 3.11+
        PY_ENG[Python Orchestrator]
        ML[ML/RL Inference]
        RISK[Risk Engine]
        STRAT[Strategies]
        
        PY_ENG --> STRAT
        STRAT --> ML
        STRAT --> RISK
    end

    OB == nanobind ==> PY_ENG
    PY_ENG == nanobind ==> OM

    subgraph Observability Stack
        PROM[Prometheus]
        GRAF[Grafana]
        LOKI[Loki Log Aggregation]
    end

    PY_ENG -. Metrics .-> PROM
    PY_ENG -. Logs .-> LOKI
    PROM -.-> GRAF
    LOKI -.-> GRAF
```

### ⏱️ Latency Budgets
- **Tick-to-Signal**: `< 10µs` (99th percentile)
- **Signal-to-Order**: `< 50µs` (99th percentile)
- **Garbage Collection (Python)**: Circumvented in the hot-path via pre-allocated contiguous memory pools.

---

## ⚙️ Technical Specifications by Subsystem

### 1. Ultra-Low-Latency C++ Core (`cpp_core/`)
The foundational execution and data ingestion layer is written purely in C++20.
- **Zero-Copy IPC**: Utilizes Lock-Free Single-Producer Single-Consumer (SPSC) Ring Buffers to transport market data from WebSocket/FIX gateways to the strategy engines without mutex contention.
- **Cache-Line Alignment**: Critical shared memory structures are padded (`alignas(64)`) to prevent false sharing and L1/L2 cache misses.
- **Deterministic Orderbook**: Implements a highly optimized L2/L3 Limit Order Book with `O(1)` Best Bid/Offer (BBO) lookups and incremental differential updates.
- **Python Bindings**: Integrated with the Python orchestrator via `nanobind`, yielding 3x-5x less call overhead and smaller binary sizes compared to legacy `pybind11`.

### 2. Machine Learning & AI Layer (`python/ml/`)
A state-of-the-art predictive layer providing live alphas and execution optimization.
- **L2LOB Predictor (Deep Learning)**: A custom CNN + Transformer architecture (inspired by DeepLOB) that extracts spatial features across order book levels and temporal relationships to forecast short-term directional price movements.
- **Spread Optimizer (Gradient Boosting)**: A `LightGBM` regression model optimized with time-series cross-validation. It dynamically predicts the statistically optimal quoting spread (in bps) given real-time volatility, inventory skew, and book imbalance.
- **Reinforcement Learning Agent**: A Proximal Policy Optimization (PPO) market maker built on `gymnasium` and `stable-baselines3`. The agent explores the optimal boundary between spread capture and inventory risk penalties.
- **Financial NLP (FinBERT)**: Batched inference pipelines evaluating raw news/tweet streams for sentiment, cached and threshold-filtered to generate hard trading signals.
- **Model Registry**: Handles versioning, metric tracking, automatic staging-to-production promotion, and PyTorch-to-ONNX exportation for eventual C++ TensorRT inference.

### 3. Quantitative Research Lab (`python/research/`)
Vectorized offline research modules designed for parity with online execution.
- **Microstructure**: Order Flow Imbalance (OFI), Volume-Synchronized Probability of Informed Trading (VPIN), Queue Position tracking, and Lee-Ready tick-rule trade classification.
- **Correlation Engine**: Rolling Pearson/Rank correlations, dynamic Beta calculation, Lead-Lag detection via cross-correlation, Granger Causality testing, and rolling PCA factor decomposition.
- **Signal Lab**: Calculates cross-sectional Information Coefficients (IC/IR), signal decay half-lives, and walk-forward turnover-adjusted Sharpe ratios.
- **Stat Arb Scanner**: Executes Engle-Granger cointegration testing, models mean-reversion half-lives using Ornstein-Uhlenbeck processes, and manages cross-asset spread z-scores.

### 4. Risk Engine (`python/risk/`)
A fail-closed, multi-tiered risk management system.
- **Pre-Trade Risk**: `O(1)` complexity checks run on the critical path, evaluating message rate limits, max notional exposure, and inventory boundaries before any packet hits the wire.
- **Post-Trade Risk**: Continuously marks-to-market (MTM) all open positions to calculate precise Unrealized/Realized PnL and average entry prices.
- **Value at Risk (VaR)**: Performs end-of-day Historical VaR, Conditional VaR (Expected Shortfall), Parametric VaR, and Monte Carlo-simulated Geometric Brownian Motion stress tests.
- **Kill Switches**: Automated, structured-logging (`structlog`) triggers that sever exchange connections and execute gradual de-risking if maximum absolute drawdowns or stale data thresholds are breached.

### 5. Observability & Data (`infra/`)
We adhere strictly to "If it's not monitored, it doesn't exist."
- **Metrics**: End-to-end `prometheus-client` instrumentation tracking system latency histograms, PnL counters, and order rates.
- **Dashboards**: Fully provisioned Grafana dashboards connecting Prometheus and Loki sources.
- **Storage**: Real-time tick data is buffered and asynchronously flushed to a `DuckDB` engine backing a partitioned `Parquet` feature store (via `pyarrow`), ensuring historical backtests match live data exactly.

---

## 🚀 Installation & Setup

### Prerequisites
- **OS**: Linux (Ubuntu 22.04+ recommended)
- **Compiler**: GCC 10+ or Clang 11+ (C++20 support required)
- **Build Tools**: CMake (3.20+), Ninja Build
- **Runtime**: Python 3.11+, Docker, Docker Compose

### Automated Deployment

```bash
# 1. Clone the repository
git clone https://github.com/ARPIT-NAYAK-LEGEND/HFT-Trading-System.git
cd HFT-Trading-System

# 2. Run the automated setup script
# This configures the venv, installs Python dependencies, and builds the C++ Core via CMake
chmod +x scripts/setup.sh
./scripts/setup.sh
```

---

## 💻 Execution & Usage

### 1. Bootstrapping Observability
To visualize live trading metrics, spin up the Dockerized infrastructure (Prometheus, Grafana, Loki, Promtail):
```bash
docker-compose up -d
```
*Access the system dashboard at `http://localhost:3000`.*

### 2. Live Paper Trading
Configure your strategy parameters in `infra/configs/config.yaml` and execute the live orchestration engine:
```bash
make run
```

### 3. High-Fidelity Backtesting
Execute the deterministic historical backtest engine. You can pass the strategy name and replay speed (`0.0` = max speed):
```bash
./scripts/run_backtest.sh adaptive_market_maker 0.0
```

### 4. Continuous ML Training Pipeline
Trigger the batched training loop to update LightGBM and PyTorch model weights based on recent Parquet data partitions:
```bash
./scripts/train_models.sh
```

---

## 🧪 Testing Protocol

The system maintains distinct test suites for the core and the analytics layer to ensure deterministic safety.

```bash
# Run the complete suite (C++ GTest + Python Pytest)
make test

# Run specifically the C++ memory/latency checks
make test-cpp

# Run specifically the Python logic/strategy tests
make test-python
```
