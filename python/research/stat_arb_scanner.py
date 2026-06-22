"""
Statistical Arbitrage Scanner — Find and evaluate cointegrated pairs.

Scans the universe for cointegrated pairs, calculates the half-life of 
mean reversion using Ornstein-Uhlenbeck processes, and tracks spread z-scores.
"""
from __future__ import annotations

import pandas as pd
import numpy as np
from dataclasses import dataclass
from typing import List, Dict, Optional, Tuple

try:
    import statsmodels.tsa.stattools as ts
    from statsmodels.regression.linear_model import OLS
    from statsmodels.tools.tools import add_constant
    HAS_STATSMODELS = True
except ImportError:
    HAS_STATSMODELS = False


@dataclass
class PairStats:
    """Statistics for a cointegrated pair."""
    symbol_y: str
    symbol_x: str
    hedge_ratio: float
    coint_t_stat: float
    coint_p_value: float
    half_life: float
    zero_crossings: int
    is_tradable: bool


class StatArbScanner:
    """Scanner for identifying and tracking cointegrated pairs."""
    
    def __init__(self, p_value_threshold: float = 0.05, min_half_life: float = 1.0, max_half_life: float = 100.0):
        if not HAS_STATSMODELS:
            raise ImportError("statsmodels is required for StatArbScanner")
        self.p_value_threshold = p_value_threshold
        self.min_half_life = min_half_life
        self.max_half_life = max_half_life

    def compute_hedge_ratio(self, y: pd.Series, x: pd.Series) -> float:
        """Compute OLS hedge ratio: y = beta * x + alpha."""
        x_const = add_constant(x)
        model = OLS(y, x_const).fit()
        return model.params.iloc[1]

    def test_cointegration(self, y: pd.Series, x: pd.Series) -> Tuple[float, float, float]:
        """
        Engle-Granger cointegration test.
        Returns: (hedge_ratio, t_stat, p_value)
        """
        hedge_ratio = self.compute_hedge_ratio(y, x)
        spread = y - hedge_ratio * x
        
        # Augmented Dickey-Fuller test on spread
        adf_stat, p_value, _, _, _, _ = ts.adfuller(spread, maxlag=1, autolag=None)
        return hedge_ratio, adf_stat, p_value

    def estimate_half_life(self, spread: pd.Series) -> float:
        """
        Estimate half-life of mean reversion using Ornstein-Uhlenbeck process.
        dy_t = theta * (mu - y_t) * dt + sigma * dW_t
        """
        spread_lag = spread.shift(1).dropna()
        spread_ret = spread.diff().dropna()
        
        # Align
        spread_lag, spread_ret = spread_lag.align(spread_ret, join='inner')
        if len(spread_lag) == 0:
            return 0.0
            
        x_const = add_constant(spread_lag)
        model = OLS(spread_ret, x_const).fit()
        theta = -model.params.iloc[1]
        
        if theta <= 0:
            return float('inf')  # Not mean reverting
            
        half_life = np.log(2) / theta
        return half_life

    def calculate_zero_crossings(self, spread: pd.Series) -> int:
        """Count how many times the spread crossed its mean."""
        mean_centered = spread - spread.mean()
        crossings = np.where(np.diff(np.sign(mean_centered)))[0]
        return len(crossings)

    def evaluate_pair(self, y: pd.Series, x: pd.Series) -> PairStats:
        """Evaluate a single pair comprehensively."""
        hedge_ratio, t_stat, p_value = self.test_cointegration(y, x)
        
        spread = y - hedge_ratio * x
        half_life = self.estimate_half_life(spread)
        crossings = self.calculate_zero_crossings(spread)
        
        is_tradable = (
            p_value < self.p_value_threshold and
            self.min_half_life <= half_life <= self.max_half_life and
            crossings > 0
        )
        
        return PairStats(
            symbol_y=y.name,
            symbol_x=x.name,
            hedge_ratio=hedge_ratio,
            coint_t_stat=t_stat,
            coint_p_value=p_value,
            half_life=half_life,
            zero_crossings=crossings,
            is_tradable=is_tradable
        )

    def scan_universe(self, prices_df: pd.DataFrame) -> List[PairStats]:
        """
        Scan a universe of assets for tradable pairs.
        
        Args:
            prices_df: DataFrame of prices (columns = symbols).
            
        Returns:
            List of PairStats for tradable pairs, sorted by p-value.
        """
        results = []
        symbols = prices_df.columns
        n = len(symbols)
        
        for i in range(n):
            for j in range(i + 1, n):
                sym1 = symbols[i]
                sym2 = symbols[j]
                
                # Test both directions: y~x and x~y
                res1 = self.evaluate_pair(prices_df[sym1], prices_df[sym2])
                if res1.is_tradable:
                    results.append(res1)
                    
                res2 = self.evaluate_pair(prices_df[sym2], prices_df[sym1])
                if res2.is_tradable:
                    results.append(res2)
                    
        return sorted(results, key=lambda x: x.coint_p_value)

    def get_spread_zscore(self, y: pd.Series, x: pd.Series, hedge_ratio: float, window: int) -> pd.Series:
        """Calculate rolling z-score of the spread."""
        spread = y - hedge_ratio * x
        rolling_mean = spread.rolling(window).mean()
        rolling_std = spread.rolling(window).std()
        return (spread - rolling_mean) / rolling_std.replace(0, np.nan)
