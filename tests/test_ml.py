"""
Tests for ML Modules and Feature Engineering.
"""
import pytest
import pandas as pd
import numpy as np
import torch
from python.ml.features import create_time_bars, prepare_ml_dataset
from python.ml.l2lob_predictor import L2LOBPredictor
from python.ml.spread_optimizer import SpreadOptimizer

def test_feature_engineering():
    # Synthetic trade data
    dates = pd.date_range("2023-01-01 10:00:00", periods=60, freq="1S")
    trades = pd.DataFrame({
        'price': np.random.normal(50000, 10, 60),
        'qty': np.random.uniform(0.1, 2.0, 60),
        'is_buyer_maker': np.random.choice([True, False], 60)
    }, index=dates)
    
    # Synthetic quote data
    quotes = pd.DataFrame({
        'bid_price': trades['price'] - 1,
        'bid_qty': 1.0,
        'ask_price': trades['price'] + 1,
        'ask_qty': 1.0
    }, index=dates)
    
    bars = create_time_bars(trades, quotes, bar_size='5s')
    assert len(bars) == 12  # 60 seconds / 5s
    assert 'open' in bars.columns
    assert 'close' in bars.columns
    assert 'volume' in bars.columns
    assert 'spread' in bars.columns
    
    X, y = prepare_ml_dataset(trades, quotes, target_horizon=1, bar_size='5s')
    assert len(X) == len(y)
    assert len(X) > 0
    assert 'ret_1' in X.columns

def test_l2lob_predictor():
    model = L2LOBPredictor(num_levels=10, d_model=32, nhead=2, num_layers=1)
    
    # Sample input: (batch, channels, levels, features)
    batch_size = 4
    x = torch.randn(batch_size, 1, 10, 4)
    
    out = model(x)
    assert out.shape == (batch_size, 3) # 3 classes: Up, Down, Neutral

def test_spread_optimizer():
    opt = SpreadOptimizer()
    assert opt.model is None
    
    # Create tiny synthetic dataset
    X = pd.DataFrame({
        'volatility': np.random.normal(0, 1, 100),
        'imbalance': np.random.normal(0, 1, 100)
    })
    y = pd.Series(np.random.normal(5, 1, 100))
    
    # Fast train for testing
    opt.train(X, y, params={'num_iterations': 2, 'verbose': -1})
    assert opt.model is not None
    
    pred = opt.predict_optimal_spread(X.iloc[0:1])
    assert len(pred) == 1
    assert pred[0] >= 0.5  # Floor applied
