#!/bin/bash
set -e

# Default parameters
SYMBOLS=("BTCUSDT" "ETHUSDT" "SOLUSDT")
START_DATE="2023-01-01"
END_DATE=$(date +%Y-%m-%d)
DATA_DIR="data/raw"

echo "========================================="
echo " HFT System - Historical Data Collection "
echo "========================================="

mkdir -p "$DATA_DIR"

# Parse args if provided
if [ "$1" != "" ]; then
    IFS=',' read -r -a SYMBOLS <<< "$1"
fi
if [ "$2" != "" ]; then
    START_DATE="$2"
fi
if [ "$3" != "" ]; then
    END_DATE="$3"
fi

echo "Symbols to collect: ${SYMBOLS[*]}"
echo "Date range: $START_DATE to $END_DATE"

# Generate dates array
curr="$START_DATE"
dates=()
while [[ "$curr" < "$END_DATE" || "$curr" == "$END_DATE" ]]; do
    dates+=("$curr")
    if [[ "$OSTYPE" == "darwin"* ]]; then
        curr=$(date -j -v+1d -f "%Y-%m-%d" "$curr" +%Y-%m-%d)
    else
        curr=$(date -I -d "$curr + 1 day")
    fi
done

# Download loop
for sym in "${SYMBOLS[@]}"; do
    echo "Processing $sym..."
    for dt in "${dates[@]}"; do
        echo "  Downloading $sym for $dt..."
        python3 -m python.data.collectors.binance_downloader "$sym" "$dt" || true
    done
done

echo "Collection complete. Data saved to $DATA_DIR"
