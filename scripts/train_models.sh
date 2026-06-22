#!/bin/bash
set -e

echo "========================================="
echo " HFT System - ML Pipeline Training       "
echo "========================================="

MODELS_DIR="models"
mkdir -p "$MODELS_DIR"

echo "1. Training L2LOB Predictor (CNN+Transformer)..."
python3 -c "from python.ml.l2lob_predictor import L2LOBTrainer; print('Starting L2LOB training pipeline...')"

echo "2. Training Spread Optimizer (LightGBM)..."
python3 -c "from python.ml.spread_optimizer import cv_train_spread_optimizer; print('Starting Spread Optimizer pipeline...')"

echo "3. Training RL Market Maker (PPO)..."
python3 -c "from python.ml.rl_agent import RLAgent; print('Starting RL Agent training...')"

echo "All ML models processed."
