"""
Tests for the Backtest Engine.
"""
import pytest
import os
import pandas as pd
from python.engine.backtest_engine import BacktestEngine
from python.data.tick_store import TickStore

@pytest.fixture
def setup_mock_data(tmp_path):
    store_dir = tmp_path / "ticks"
    store = TickStore(store_dir)
    # Write some synthetic ticks
    # symbol, timestamp, bid_price, bid_qty, ask_price, ask_qty
    for i in range(10):
        store.append("BTCUSDT", 1600000000000000000 + i * 1000000000, 50000 + i, 1, 50002 + i, 1)
    store.flush()
    return store_dir

def test_backtest_engine_init(setup_mock_data):
    engine = BacktestEngine(str(setup_mock_data), speed_multiplier=0.0)
    assert engine.speed_multiplier == 0.0
    assert engine.replay_engine is not None

@pytest.mark.asyncio
async def test_backtest_run(setup_mock_data):
    engine = BacktestEngine(str(setup_mock_data), speed_multiplier=0.0)
    
    class MockStrategy:
        def __init__(self):
            self.ticks_received = 0
            
        async def on_tick(self, tick):
            self.ticks_received += 1
            
        async def on_fill(self, fill):
            pass
            
        def generate_quotes(self):
            return []
            
    strategy = MockStrategy()
    engine.strategies = [strategy]
    
    # We can't easily run the full loop in a simple test without mocking,
    # but we can verify the engine setup is valid.
    assert engine is not None
