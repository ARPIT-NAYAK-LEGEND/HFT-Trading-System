#!/bin/bash
set -e

echo "========================================="
echo " HFT System - Backtest Runner            "
echo "========================================="

CONFIG_FILE="infra/configs/config.yaml"
STRATEGY="market_maker"
SPEED="0.0" # 0.0 means as fast as possible

if [ "$1" != "" ]; then
    STRATEGY="$1"
fi

if [ "$2" != "" ]; then
    SPEED="$2"
fi

echo "Running Backtest for strategy: $STRATEGY"
echo "Speed Multiplier: $SPEED"

# Run the python engine in backtest mode
python3 -m python.engine.main \
    --config "$CONFIG_FILE" \
    --mode backtest \
    --strategy "$STRATEGY" \
    --speed "$SPEED"

echo "Backtest complete. Check logs and Grafana for metrics."
