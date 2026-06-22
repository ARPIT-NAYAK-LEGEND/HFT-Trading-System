"""
Tests for Strategy implementations.
"""
import pytest
from python.strategies.market_maker import AdaptiveMarketMaker
from python.strategies.stat_arb import StatArbStrategy
from python.strategies.momentum import MomentumStrategy

@pytest.fixture
def mm_config():
    return {
        "base_spread_bps": 5.0,
        "inventory_limit": 10.0,
        "order_size": 1.0,
        "skew_factor": 0.5
    }

@pytest.fixture
def stat_arb_config():
    return {
        "pair": ["BTCUSDT", "ETHUSDT"],
        "entry_zscore": 2.0,
        "exit_zscore": 0.0,
        "order_size": 1.0,
        "hedge_ratio": 15.0
    }

@pytest.fixture
def momentum_config():
    return {
        "symbol": "BTCUSDT",
        "fast_window": 10,
        "slow_window": 30,
        "trend_threshold": 0.001,
        "order_size": 1.0
    }

@pytest.mark.asyncio
async def test_market_maker_lifecycle(mm_config):
    strategy = AdaptiveMarketMaker(mm_config)
    assert strategy.name == "adaptive_market_maker"
    
    # Tick update
    tick = {
        "symbol": "BTCUSDT",
        "mid_price": 50000.0,
        "spread_bps": 2.0,
        "volatility": 0.001
    }
    await strategy.on_tick(tick)
    
    # Generate quotes
    quotes = strategy.generate_quotes()
    assert len(quotes) == 2
    assert quotes[0]["side"] == "BID"
    assert quotes[1]["side"] == "ASK"
    
    # Fill update
    fill = {
        "symbol": "BTCUSDT",
        "side": "BID",
        "qty": 1.0,
        "price": 49995.0
    }
    await strategy.on_fill(fill)
    assert strategy.current_position["BTCUSDT"] == 1.0

@pytest.mark.asyncio
async def test_stat_arb_lifecycle(stat_arb_config):
    strategy = StatArbStrategy(stat_arb_config)
    assert strategy.name == "stat_arb"
    
    # Initial state
    quotes = strategy.generate_quotes()
    assert len(quotes) == 0

@pytest.mark.asyncio
async def test_momentum_lifecycle(momentum_config):
    strategy = MomentumStrategy(momentum_config)
    assert strategy.name == "momentum"
