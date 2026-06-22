"""
Value at Risk (VaR) Engine.

Calculates Historical, Parametric, and Monte Carlo VaR/CVaR,
and performs portfolio-level stress testing.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from typing import Dict, List, Tuple


class ValueAtRisk:
    """Comprehensive VaR and Stress Testing Engine."""
    
    def __init__(self, confidence_level: float = 0.99):
        self.confidence_level = confidence_level

    # ── Historical VaR ───────────────────────────────────────────────

    def historical_var(self, returns: pd.Series) -> float:
        """Calculate historical Value at Risk."""
        if returns.empty:
            return 0.0
        percentile = (1 - self.confidence_level) * 100
        return np.percentile(returns, percentile)

    def historical_cvar(self, returns: pd.Series) -> float:
        """Calculate historical Conditional Value at Risk (Expected Shortfall)."""
        if returns.empty:
            return 0.0
        var = self.historical_var(returns)
        tail_losses = returns[returns <= var]
        if tail_losses.empty:
            return var
        return tail_losses.mean()

    # ── Parametric VaR ───────────────────────────────────────────────

    def parametric_var(self, returns: pd.Series) -> float:
        """Calculate parametric Value at Risk assuming normal distribution."""
        if returns.empty:
            return 0.0
        from scipy.stats import norm
        mean = returns.mean()
        std = returns.std()
        return norm.ppf(1 - self.confidence_level, mean, std)

    def portfolio_parametric_var(self, weights: np.ndarray, cov_matrix: np.ndarray, portfolio_value: float = 1.0) -> float:
        """Calculate parametric VaR for a multi-asset portfolio."""
        from scipy.stats import norm
        # Portfolio variance = w^T * Cov * w
        port_variance = np.dot(weights.T, np.dot(cov_matrix, weights))
        port_std = np.sqrt(port_variance)
        
        # Assuming mean return is 0 for short horizons
        z_score = norm.ppf(1 - self.confidence_level)
        return portfolio_value * z_score * port_std

    # ── Monte Carlo VaR ──────────────────────────────────────────────

    def monte_carlo_var(self, returns: pd.Series, num_simulations: int = 10000, horizon_days: int = 1) -> float:
        """Calculate Monte Carlo VaR using Geometric Brownian Motion."""
        if returns.empty:
            return 0.0
            
        mu = returns.mean()
        sigma = returns.std()
        
        # Simulate future returns
        simulated_returns = np.random.normal(mu * horizon_days, sigma * np.sqrt(horizon_days), num_simulations)
        
        percentile = (1 - self.confidence_level) * 100
        return np.percentile(simulated_returns, percentile)

    # ── Stress Testing ───────────────────────────────────────────────

    def stress_test(self, positions: Dict[str, float], current_prices: Dict[str, float], scenarios: List[Dict[str, float]]) -> List[float]:
        """
        Evaluate portfolio PnL under predefined stress scenarios.
        
        Args:
            positions: Dict of symbol -> quantity
            current_prices: Dict of symbol -> current price
            scenarios: List of dicts mapping symbol -> percentage shock (e.g., -0.2 for 20% drop)
            
        Returns:
            List of PnL impacts for each scenario.
        """
        impacts = []
        for scenario in scenarios:
            pnl = 0.0
            for sym, pos in positions.items():
                if sym in current_prices and sym in scenario:
                    price_shock = scenario[sym]
                    pnl += pos * current_prices[sym] * price_shock
            impacts.append(pnl)
        return impacts
