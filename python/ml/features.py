"""
Feature Engineering — Build and align time-series features for ML models.

Transforms raw tick and book data into time-aligned feature vectors
(bars) for training and online inference.
"""
from __future__ import annotations

import pandas as pd
import numpy as np
from typing import List, Optional, Tuple


def create_time_bars(
    trades_df: pd.DataFrame, 
    quotes_df: Optional[pd.DataFrame] = None,
    bar_size: str = '1s'
) -> pd.DataFrame:
    """
    Aggregate raw trades into time bars (OHLCV) and align with latest quotes.
    
    Args:
        trades_df: Must have datetime index, columns ['price', 'qty', 'is_buyer_maker']
        quotes_df: Optional, datetime index, columns ['bid_price', 'bid_qty', 'ask_price', 'ask_qty']
        bar_size: Pandas frequency string (e.g., '1s', '1min')
    """
    # 1. OHLCV from trades
    if trades_df.empty:
        return pd.DataFrame()
        
    bars = trades_df.resample(bar_size).agg({
        'price': ['first', 'max', 'min', 'last'],
        'qty': 'sum'
    })
    bars.columns = ['open', 'high', 'low', 'close', 'volume']
    
    # Buy/Sell volume breakdown
    trades_df['buy_vol'] = np.where(~trades_df['is_buyer_maker'], trades_df['qty'], 0)
    trades_df['sell_vol'] = np.where(trades_df['is_buyer_maker'], trades_df['qty'], 0)
    
    vol_bars = trades_df.resample(bar_size).agg({
        'buy_vol': 'sum',
        'sell_vol': 'sum',
        'price': 'count'
    }).rename(columns={'price': 'trade_count'})
    
    bars = pd.concat([bars, vol_bars], axis=1)
    
    # Imbalance
    bars['volume_imbalance'] = (bars['buy_vol'] - bars['sell_vol']) / bars['volume'].replace(0, 1)
    
    # 2. Quote alignment (Sample last quote in each bar)
    if quotes_df is not None and not quotes_df.empty:
        quote_bars = quotes_df.resample(bar_size).last().ffill()
        bars = pd.concat([bars, quote_bars], axis=1)
        
        # Microprice
        total_qty = bars['bid_qty'] + bars['ask_qty']
        bars['microprice'] = (bars['bid_price'] * bars['ask_qty'] + bars['ask_price'] * bars['bid_qty']) / total_qty.replace(0, 1)
        
        # Spread
        bars['spread'] = bars['ask_price'] - bars['bid_price']
        bars['spread_bps'] = (bars['spread'] / bars['close']) * 10000
        
        # Book Imbalance
        bars['book_imbalance'] = (bars['bid_qty'] - bars['ask_qty']) / total_qty.replace(0, 1)

    return bars.ffill()


def create_lagged_features(
    df: pd.DataFrame, 
    columns: List[str], 
    lags: List[int]
) -> pd.DataFrame:
    """Create lagged versions of specified features."""
    features = pd.DataFrame(index=df.index)
    for col in columns:
        if col not in df.columns:
            continue
        for lag in lags:
            features[f"{col}_lag_{lag}"] = df[col].shift(lag)
    return features


def create_rolling_features(
    df: pd.DataFrame, 
    columns: List[str], 
    windows: List[int]
) -> pd.DataFrame:
    """Create rolling mean and std features."""
    features = pd.DataFrame(index=df.index)
    for col in columns:
        if col not in df.columns:
            continue
        for w in windows:
            features[f"{col}_mean_{w}"] = df[col].rolling(w).mean()
            features[f"{col}_std_{w}"] = df[col].rolling(w).std()
    return features


def prepare_ml_dataset(
    trades_df: pd.DataFrame, 
    quotes_df: pd.DataFrame,
    target_horizon: int = 5,
    bar_size: str = '1s'
) -> Tuple[pd.DataFrame, pd.Series]:
    """
    Complete pipeline to prepare features and target for supervised ML.
    
    Target is future return (in bps) over `target_horizon` bars.
    """
    # 1. Base Bars
    df = create_time_bars(trades_df, quotes_df, bar_size)
    
    # 2. Features
    cols_to_lag = ['close', 'volume', 'volume_imbalance', 'book_imbalance', 'spread']
    lags = [1, 2, 3, 5, 10]
    lagged = create_lagged_features(df, cols_to_lag, lags)
    
    cols_to_roll = ['close', 'volume_imbalance', 'book_imbalance']
    windows = [5, 15, 30]
    rolling = create_rolling_features(df, cols_to_roll, windows)
    
    # Returns (momentum features)
    df['ret_1'] = df['close'].pct_change()
    df['ret_5'] = df['close'].pct_change(5)
    df['ret_15'] = df['close'].pct_change(15)
    
    # Combine
    X = pd.concat([df, lagged, rolling], axis=1)
    
    # 3. Target (Forward return in basis points)
    y = (df['close'].shift(-target_horizon) / df['close'] - 1.0) * 10000
    y.name = 'target_bps'
    
    # Drop NaNs created by lagging/shifting
    valid_idx = X.dropna().index.intersection(y.dropna().index)
    
    return X.loc[valid_idx], y.loc[valid_idx]
