#!/bin/bash
set -e

echo "Setting up HFT System v2.0..."

# Create Python virtual environment
python3 -m venv .venv
source .venv/bin/activate

# Install requirements
if [ -f "requirements.txt" ]; then
    pip install -r requirements.txt
else
    pip install cmake ninja pytest structlog pyarrow pydantic prometheus_client nanobind pandas numpy lightgbm statsmodels stable-baselines3 gym transformers torch
    pip freeze > requirements.txt
fi

# Build C++ core
mkdir -p build
cd build
cmake -G Ninja ..
ninja
cd ..

echo "Setup complete!"
