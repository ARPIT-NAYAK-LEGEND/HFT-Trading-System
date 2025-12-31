# HFT Trading System
This repo contains a high-frequency trading system designed for cryptocurrency market making. It features a hybrid Python and C++ architecture, combining Python's ease of use for strategy and analytics with C++'s performance for latency-sensitive operations. The system consumes live order book data, executes a market-making strategy with adaptive parameters, and provides real-time performance monitoring through a web-based dashboard.

## Key Features

*   **Hybrid Architecture**: A C++ core for low-latency order book management and execution simulation, integrated with a Python environment for strategy, risk, and analytics.
*   **Live Market Data**: Connects to the Binance WebSocket API to stream real-time L2 `bookTicker` data for live paper trading.
*   **Market-Making Strategy**: Implements a market-making strategy with adaptive spreads based on market volatility and inventory skew to manage position risk.
*   **Real-time Risk Management**: Enforces risk controls including maximum position limits and a max loss kill-switch to protect capital.
*   **Performance Analytics**: Tracks and calculates key metrics such as PnL, Sharpe ratio, max drawdown, and nanosecond-level execution latency.
*   **Observability**: Features a real-time web dashboard built with Streamlit, which visualizes the PnL curve, latency distribution, and other critical metrics.

## System Architecture

The system is designed with a clear separation between the high-level trading logic and the performance-critical core.

1.  **C++ Core (`cpp_core`)**:
    *   Handles the management of the order book (`OrderBook`), processing bid and ask updates efficiently.
    *   Includes a simulated `ExecutionEngine` to measure the latency of trade execution logic in nanoseconds.
    *   Exposed to Python using `pybind11` for seamless integration.

2.  **Python Engine (`python/`)**:
    *   **`main.py`**: The central orchestrator. It initializes all components and processes incoming market data ticks.
    *   **`market_data.py`**: Manages the WebSocket connection to the Binance exchange for live data feeds.
    *   **`strategy.py`**: Contains the `MarketMaker` class, which calculates bid/ask quotes based on mid-price, volatility, and current inventory.
    *   **`risk.py`**: The `RiskManager` class monitors the trading position and Profit and Loss (PnL), enforcing predefined risk limits.
    *   **`analytics.py`**: Collects and computes performance statistics over time.
    *   **`backtest.py`**: A simple backtester that reads historical tick data from a CSV file to test the strategy.

3.  **Real-Time Dashboard (`web_dashboard.py`)**:
    *   The Python trading engine writes its state (PnL, position, latency, etc.) to a `shared_state.json` file.
    *   A separate Streamlit application reads this file in a loop and dynamically updates charts and metrics, providing a live view of the system's performance.

## Technology Stack

*   **Core**: C++17, Python 3
*   **Interoperability**: Pybind11
*   **Build System**: CMake
*   **Python Libraries**: NumPy, Streamlit, websocket-client
*   **State Management**: A JSON file (`shared_state.json`) is used for inter-process communication between the trading engine and the dashboard.

## Installation

### Prerequisites

*   A C++17 compliant compiler (e.g., GCC, Clang)
*   CMake (version 3.15 or higher)
*   Python 3.8+ and Pip

### Setup

1.  **Clone the repository:**
    ```bash
    git clone https://github.com/ARPIT-NAYAK-LEGEND/HFT-Trading-System.git
    cd HFT-Trading-System
    ```

2.  **Install Python dependencies:**
    ```bash
    pip install -r requirements.txt
    pip install numpy streamlit websocket-client pybind11
    ```

3.  **Build the C++ core module:**
    ```bash
    # Create and navigate to the build directory
    mkdir build
    cd build

    # Configure the build with CMake
    cmake ..

    # Compile the C++ module
    make

    # Copy the compiled module to the python directory
    # (The name may vary based on OS, e.g., cppcore.cpython-310-x86_64-linux-gnu.so)
    cp cppcore.*.so ../python/
    ```

## Usage

The system can be run in two modes: live paper trading or backtesting. The mode is controlled by the `MODE` variable in `python/main.py`.

### 1. Live Trading Mode

In this mode, the system connects to the Binance WebSocket and performs paper trading on the `BTCUSDT` pair.

1.  **Start the Trading Engine:**
    *   Ensure `MODE = "LIVE"` in `python/main.py`.
    *   Navigate to the `python` directory and run the main script.
    ```bash
    cd python
    python main.py
    ```
    You will see live trading logs printed to the console.

2.  **Launch the Dashboard:**
    *   In a **new terminal window**, run the Streamlit dashboard application from the root directory.
    ```bash
    streamlit run web_dashboard.py
    ```
    Open your web browser to the local URL provided by Streamlit to view the live performance dashboard.

### 2. Backtest Mode

In this mode, the system runs the strategy on the sample data provided in `data/sample_ticks.csv`.

1.  **Configure for Backtesting:**
    *   Open `python/main.py` and change the mode variable: `MODE = "BACKTEST"`.

2.  **Run the Backtest:**
    ```bash
    cd python
    python main.py
    ```
    The backtest will run to completion, and then it will print the final Sharpe Ratio and Max Drawdown, followed by displaying performance charts using Matplotlib.
