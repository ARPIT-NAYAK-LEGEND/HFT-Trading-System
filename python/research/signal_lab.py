"""
Signal Lab — Evaluate alpha signals with walk-forward analysis.

Provides tools to compute Information Coefficient (IC), signal decay,
portfolio turnover, and walk-forward Sharpe ratio for alpha research.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from typing import Dict, List, Optional, Tuple
from dataclasses import dataclass


@dataclass
class SignalMetrics:
    """Metrics for a single alpha signal."""
    name: str
    ic_mean: float
    ic_std: float
    ic_ir: float  # Information Ratio of IC
    sharpe: float
    max_drawdown: float
    turnover: float
    decay_half_life: float


def compute_information_coefficient(
    signals: pd.DataFrame, 
    forward_returns: pd.DataFrame,
    method: str = 'spearman'
) -> pd.Series:
    """
    Calculate cross-sectional Information Coefficient (Rank IC).
    
    Args:
        signals: DataFrame of alpha signals (index=time, columns=assets).
        forward_returns: DataFrame of future returns for the same assets.
        method: 'spearman' (rank IC) or 'pearson' (normal IC).
        
    Returns:
        Series of IC values over time.
    """
    # Align DataFrames
    aligned_sig, aligned_ret = signals.align(forward_returns, join='inner')
    
    ic_series = aligned_sig.corrwith(aligned_ret, axis=1, method=method)
    return ic_series.rename("IC")


def compute_signal_decay(
    signals: pd.DataFrame,
    returns: pd.DataFrame,
    max_lag: int = 10
) -> pd.Series:
    """
    Compute how fast a signal's predictive power decays over time.
    
    Args:
        signals: DataFrame of signals.
        returns: DataFrame of period-by-period returns.
        max_lag: Number of forward periods to test.
        
    Returns:
        Series of average IC for each lag 1..max_lag.
    """
    decays = {}
    for lag in range(1, max_lag + 1):
        # Forward returns over 'lag' periods
        # e.g. lag=1 means return from t to t+1
        fwd_ret = returns.shift(-lag)
        ic = compute_information_coefficient(signals, fwd_ret)
        decays[lag] = ic.mean()
        
    return pd.Series(decays, name="Signal_Decay")


def estimate_half_life(decay_series: pd.Series) -> float:
    """Estimate the half-life of a signal's IC decay."""
    if len(decay_series) < 2 or decay_series.iloc[0] <= 0:
        return 0.0
    
    # Fit exponential decay: y = a * e^(-b * x) => ln(y) = ln(a) - b * x
    # Filter out non-positive ICs
    valid = decay_series[decay_series > 0]
    if len(valid) < 2:
        return 0.0
        
    x = valid.index.values
    y = np.log(valid.values)
    
    # Linear fit
    A = np.vstack([x, np.ones(len(x))]).T
    b, a = np.linalg.lstsq(A, y, rcond=None)[0]
    
    if b >= 0:
        return 0.0  # Not decaying
        
    # half_life = ln(2) / -b
    return np.log(2) / -b


def compute_turnover(signals: pd.DataFrame) -> pd.Series:
    """
    Calculate the cross-sectional turnover of a signal.
    
    Assumes signals are portfolio weights summing to 1 (or 0 for market neutral).
    Turnover = sum(|w_t - w_{t-1}|) / 2
    """
    weights = signals.div(signals.abs().sum(axis=1), axis=0).fillna(0)
    delta = weights.diff().abs().sum(axis=1) / 2.0
    return delta.rename("Turnover")


def walk_forward_sharpe(
    portfolio_returns: pd.Series, 
    periods_per_year: int = 252 * 24 * 60  # Minute data default
) -> float:
    """Annualized Sharpe ratio for given returns."""
    if len(portfolio_returns) < 2 or portfolio_returns.std() == 0:
        return 0.0
    return np.sqrt(periods_per_year) * (portfolio_returns.mean() / portfolio_returns.std())


def evaluate_signal(
    name: str,
    signals: pd.DataFrame,
    returns: pd.DataFrame,
    cost_bps: float = 1.0,
    periods_per_year: int = 252 * 24 * 60
) -> SignalMetrics:
    """
    Complete evaluation of an alpha signal.
    
    Args:
        name: Name of the signal.
        signals: Raw signal values.
        returns: Period returns.
        cost_bps: Transaction cost in basis points.
        periods_per_year: For annualization.
    """
    # 1. IC Metrics
    # Predict next period return
    fwd_ret = returns.shift(-1)
    ic_series = compute_information_coefficient(signals, fwd_ret)
    ic_mean = ic_series.mean()
    ic_std = ic_series.std()
    ic_ir = ic_mean / ic_std if ic_std > 0 else 0.0
    
    # 2. Portfolio Construction (Rank-based long-short)
    # Rank cross-sectionally, mean 0, sum of abs = 1
    ranks = signals.rank(axis=1)
    weights = ranks.sub(ranks.mean(axis=1), axis=0)
    weights = weights.div(weights.abs().sum(axis=1), axis=0).fillna(0)
    
    # 3. Portfolio Returns
    # Return at t is driven by weights at t-1 applied to returns at t
    port_returns = (weights.shift(1) * returns).sum(axis=1)
    
    # 4. Turnover and Costs
    turnover_series = weights.diff().abs().sum(axis=1) / 2.0
    costs = turnover_series * (cost_bps / 10000.0)
    net_returns = port_returns - costs
    
    # 5. Performance Metrics
    sharpe = walk_forward_sharpe(net_returns, periods_per_year)
    
    cum_ret = (1 + net_returns).cumprod()
    peak = cum_ret.cummax()
    drawdown = (peak - cum_ret) / peak
    max_dd = drawdown.max()
    
    # 6. Decay
    decay_series = compute_signal_decay(signals, returns, max_lag=10)
    half_life = estimate_half_life(decay_series)
    
    return SignalMetrics(
        name=name,
        ic_mean=ic_mean,
        ic_std=ic_std,
        ic_ir=ic_ir,
        sharpe=sharpe,
        max_drawdown=max_dd,
        turnover=turnover_series.mean(),
        decay_half_life=half_life
    )
