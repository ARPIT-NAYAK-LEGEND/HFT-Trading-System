"""
Correlation Engine — Lead-lag detection, rolling beta, and pair analysis.

Provides rolling correlation matrices, Granger causality testing,
lead-lag relationship detection, and PCA-based factor decomposition.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from dataclasses import dataclass
from typing import Dict, List, Tuple


@dataclass
class LeadLagResult:
    """Result of a lead-lag analysis between two series."""
    leader: str
    lagger: str
    optimal_lag: int
    correlation_at_lag: float
    correlations: Dict[int, float]
    is_significant: bool


@dataclass
class GrangerResult:
    """Result of Granger causality test."""
    cause: str
    effect: str
    f_statistic: float
    p_value: float
    optimal_lag: int
    is_significant: bool


def rolling_correlation(
    series1: pd.Series, series2: pd.Series, window: int = 60
) -> pd.Series:
    """Rolling Pearson correlation between two return series."""
    return series1.rolling(window).corr(series2).rename("rolling_corr")


def rolling_beta(
    asset_returns: pd.Series, benchmark_returns: pd.Series, window: int = 60
) -> pd.Series:
    """Rolling beta = Cov(asset, bench) / Var(bench)."""
    cov = asset_returns.rolling(window).cov(benchmark_returns)
    var = benchmark_returns.rolling(window).var()
    return (cov / var.replace(0, np.nan)).fillna(0).rename("rolling_beta")


def rolling_alpha(
    asset_returns: pd.Series, benchmark_returns: pd.Series, window: int = 60
) -> pd.Series:
    """Rolling Jensen's alpha = E[r_asset] - beta * E[r_bench]."""
    beta = rolling_beta(asset_returns, benchmark_returns, window)
    alpha = (
        asset_returns.rolling(window).mean()
        - beta * benchmark_returns.rolling(window).mean()
    )
    return alpha.rename("rolling_alpha")


def lead_lag_correlation(
    series1: pd.Series, series2: pd.Series, max_lag: int = 20
) -> Dict[int, float]:
    """Cross-correlation at multiple lags to find lead-lag relationships."""
    corrs = {}
    for lag in range(-max_lag, max_lag + 1):
        if lag < 0:
            corrs[lag] = series1.iloc[-lag:].corr(series2.iloc[:lag])
        elif lag > 0:
            corrs[lag] = series1.iloc[:-lag].corr(series2.iloc[lag:])
        else:
            corrs[lag] = series1.corr(series2)
    return corrs


def detect_lead_lag(
    returns_df: pd.DataFrame, max_lag: int = 20, min_correlation: float = 0.1
) -> List[LeadLagResult]:
    """Detect lead-lag relationships across all pairs in a returns matrix."""
    results = []
    symbols = returns_df.columns.tolist()
    for i in range(len(symbols)):
        for j in range(i + 1, len(symbols)):
            s1, s2 = symbols[i], symbols[j]
            corrs = lead_lag_correlation(returns_df[s1], returns_df[s2], max_lag)
            optimal_lag = max(corrs, key=lambda k: abs(corrs[k]))
            best_corr = corrs[optimal_lag]
            if abs(best_corr) >= min_correlation:
                leader = s1 if optimal_lag > 0 else s2
                lagger = s2 if optimal_lag > 0 else s1
                results.append(LeadLagResult(
                    leader=leader, lagger=lagger,
                    optimal_lag=abs(optimal_lag),
                    correlation_at_lag=best_corr,
                    correlations=corrs,
                    is_significant=abs(best_corr) >= min_correlation,
                ))
    return sorted(results, key=lambda r: abs(r.correlation_at_lag), reverse=True)


def granger_causality_test(
    series1: pd.Series, series2: pd.Series,
    max_lag: int = 10, significance_level: float = 0.05
) -> GrangerResult:
    """Test whether series1 Granger-causes series2."""
    try:
        from statsmodels.tsa.stattools import grangercausalitytests
    except ImportError:
        return GrangerResult(
            cause=series1.name or "s1", effect=series2.name or "s2",
            f_statistic=0.0, p_value=1.0, optimal_lag=0, is_significant=False,
        )
    data = pd.concat([series2, series1], axis=1).dropna()
    if len(data) < max_lag * 3:
        return GrangerResult(
            cause=series1.name or "s1", effect=series2.name or "s2",
            f_statistic=0.0, p_value=1.0, optimal_lag=0, is_significant=False,
        )
    results = grangercausalitytests(data, maxlag=max_lag, verbose=False)
    best_lag, best_pvalue, best_fstat = 1, 1.0, 0.0
    for lag in range(1, max_lag + 1):
        p = results[lag][0]["ssr_ftest"][1]
        f = results[lag][0]["ssr_ftest"][0]
        if p < best_pvalue:
            best_pvalue, best_fstat, best_lag = p, f, lag
    return GrangerResult(
        cause=series1.name or "s1", effect=series2.name or "s2",
        f_statistic=best_fstat, p_value=best_pvalue,
        optimal_lag=best_lag, is_significant=best_pvalue < significance_level,
    )


def correlation_change_detector(
    returns_df: pd.DataFrame, short_window: int = 20,
    long_window: int = 100, threshold: float = 0.3
) -> pd.DataFrame:
    """Detect regime changes via short-term vs long-term correlation divergence."""
    symbols = returns_df.columns.tolist()
    changes = []
    for i in range(len(symbols)):
        for j in range(i + 1, len(symbols)):
            s1, s2 = symbols[i], symbols[j]
            short_c = returns_df[s1].rolling(short_window).corr(returns_df[s2]).iloc[-1]
            long_c = returns_df[s1].rolling(long_window).corr(returns_df[s2]).iloc[-1]
            delta = short_c - long_c
            if abs(delta) >= threshold:
                changes.append({
                    "pair": f"{s1}/{s2}", "short_corr": round(short_c, 4),
                    "long_corr": round(long_c, 4), "delta": round(delta, 4),
                    "regime_shift": "convergence" if delta > 0 else "divergence",
                })
    return pd.DataFrame(changes)


def rolling_pca(
    returns_df: pd.DataFrame, n_components: int = 3, window: int = 252
) -> Tuple[np.ndarray, np.ndarray, float]:
    """Rolling PCA on return matrix for factor decomposition."""
    recent = returns_df.iloc[-window:].dropna(axis=1)
    if recent.shape[1] < n_components or len(recent) < n_components:
        return np.array([]), np.array([]), 0.0
    standardized = (recent - recent.mean()) / recent.std().replace(0, 1)
    cov_matrix = standardized.cov().values
    eigenvalues, eigenvectors = np.linalg.eigh(cov_matrix)
    idx = np.argsort(eigenvalues)[::-1]
    eigenvalues = eigenvalues[idx][:n_components]
    eigenvectors = eigenvectors[:, idx][:, :n_components]
    explained_ratio = eigenvalues / cov_matrix.trace() if cov_matrix.trace() > 0 else eigenvalues * 0
    return eigenvectors, explained_ratio, float(explained_ratio.sum())
