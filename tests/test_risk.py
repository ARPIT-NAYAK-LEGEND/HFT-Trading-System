"""
Tests for Risk Engine modules.
"""
import pytest
import pandas as pd
import numpy as np
from python.risk.risk_manager import RiskManager
from python.utils.config import RiskConfig
from python.risk.kill_switch import KillSwitch
from python.risk.var import ValueAtRisk

@pytest.fixture
def risk_config():
    return RiskConfig(
        max_position=2.0, 
        max_notional=100000.0, 
        max_drawdown=5000.0,
        daily_loss_limit=1000.0, 
        order_rate_limit=10, 
        stale_data_timeout_ms=1000
    )

def test_risk_manager_pre_trade(risk_config):
    rm = RiskManager(risk_config)
    
    # Normal trade
    assert rm.check_pre_trade("BTCUSDT", 1.0, 50000.0) == True
    
    # Position limit exceeded
    assert rm.check_pre_trade("BTCUSDT", 3.0, 50000.0) == False
    
    # Notional limit exceeded
    assert rm.check_pre_trade("BTCUSDT", 2.0, 60000.0) == False

def test_risk_manager_post_trade_and_mtm(risk_config):
    rm = RiskManager(risk_config)
    
    rm.update_position("BTCUSDT", 1.0, 50000.0)
    assert rm.positions["BTCUSDT"] == 1.0
    assert rm.average_entry_prices["BTCUSDT"] == 50000.0
    
    # Price goes up, unrealized profit
    rm.update_mtm({"BTCUSDT": 51000.0})
    assert rm.unrealized_pnl == 1000.0
    assert rm.current_equity == 1000.0
    
    # Close half position at profit
    rm.update_position("BTCUSDT", -0.5, 51000.0)
    assert rm.positions["BTCUSDT"] == 0.5
    assert rm.daily_realized_pnl == 500.0

def test_kill_switch():
    triggered = False
    def on_trigger():
        nonlocal triggered
        triggered = True
        
    ks = KillSwitch(max_drawdown=100.0, stale_data_ms=1000, on_trigger=on_trigger)
    
    ks.update_equity(1000.0)
    assert ks.peak_equity == 1000.0
    
    ks.update_equity(950.0)
    assert not triggered
    
    ks.update_equity(850.0) # Drawdown = 150 > 100
    assert triggered
    assert ks.trigger_reason.startswith("Max drawdown exceeded")

def test_value_at_risk():
    var_engine = ValueAtRisk(confidence_level=0.99)
    returns = pd.Series(np.random.normal(0.001, 0.02, 1000))
    
    h_var = var_engine.historical_var(returns)
    assert h_var < 0.0
    
    p_var = var_engine.parametric_var(returns)
    assert p_var < 0.0
    
    cvar = var_engine.historical_cvar(returns)
    assert cvar < h_var
