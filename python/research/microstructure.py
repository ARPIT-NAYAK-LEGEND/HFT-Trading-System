"""
Microstructure Analysis — Order flow, toxicity, and queue estimation.

Provides production-grade implementations of OFI, VPIN, tick-rule
trade classification, queue position estimation, and rolling
microstructure statistics for alpha signal generation.
"""
from __future__ import annotations

import numpy as np
import pandas as pd
from dataclasses import dataclass, field
from typing import List, Optional


# ── Data Structures ────────────────────────────────────────────────

@dataclass
class MicrostructureSnapshot:
    """Point-in-time microstructure features."""
    timestamp: int
    symbol: str
    ofi: float = 0.0
    vpin: float = 0.0
    trade_imbalance: float = 0.0
    effective_spread: float = 0.0
    realized_spread: float = 0.0
    price_impact: float = 0.0
    kyle_lambda: float = 0.0


# ── Order Flow Imbalance (OFI) ─────────────────────────────────────

def calculate_ofi(quotes_df: pd.DataFrame) -> pd.Series:
    """
    Calculate Order Flow Imbalance from L2 quote data.

    Uses the methodology from Cont, Kukanov & Stoikov (2014):
      OFI = Δe_bid - Δe_ask
    where e_bid/e_ask are derived from price-contingent queue changes.

    Args:
        quotes_df: DataFrame with columns [bid_price, bid_qty, ask_price, ask_qty]

    Returns:
        Series of OFI values, same index as input.
    """
    bp = quotes_df["bid_price"]
    bq = quotes_df["bid_qty"]
    ap = quotes_df["ask_price"]
    aq = quotes_df["ask_qty"]

    bp_diff = bp.diff()
    ap_diff = ap.diff()
    bq_diff = bq.diff()
    aq_diff = aq.diff()

    # Bid contribution
    e_bid = np.where(
        bp_diff > 0, bq,                          # price improved → new queue
        np.where(bp_diff == 0, bq_diff,            # same price → queue delta
                 -bq.shift(1))                     # price worsened → lost queue
    )

    # Ask contribution
    e_ask = np.where(
        ap_diff < 0, aq,                           # price improved → new queue
        np.where(ap_diff == 0, aq_diff,            # same price → queue delta
                 -aq.shift(1))                     # price worsened → lost queue
    )

    return pd.Series(e_bid - e_ask, index=quotes_df.index, name="ofi")


def weighted_ofi(quotes_df: pd.DataFrame, depth_levels: int = 5) -> pd.Series:
    """
    Weighted OFI across multiple depth levels.

    Deeper levels get exponentially decaying weights.

    Args:
        quotes_df: DataFrame with columns bid_price_0..N, bid_qty_0..N, etc.
        depth_levels: Number of levels to include.

    Returns:
        Weighted OFI series.
    """
    weights = np.exp(-np.arange(depth_levels) * 0.5)
    weights /= weights.sum()

    total_ofi = pd.Series(0.0, index=quotes_df.index)

    for i in range(depth_levels):
        bp_col = f"bid_price_{i}"
        bq_col = f"bid_qty_{i}"
        ap_col = f"ask_price_{i}"
        aq_col = f"ask_qty_{i}"

        if not all(c in quotes_df.columns for c in [bp_col, bq_col, ap_col, aq_col]):
            break

        level_df = quotes_df[[bp_col, bq_col, ap_col, aq_col]].rename(columns={
            bp_col: "bid_price", bq_col: "bid_qty",
            ap_col: "ask_price", aq_col: "ask_qty",
        })
        total_ofi += weights[i] * calculate_ofi(level_df)

    return total_ofi.rename("weighted_ofi")


# ── VPIN ───────────────────────────────────────────────────────────

class VPINCalculator:
    """
    Volume-Synchronized Probability of Informed Trading.

    Uses the bulk classification method from Easley, Lopez de Prado & O'Hara (2012).
    """

    def __init__(self, volume_bucket_size: float, n_buckets: int = 50):
        self.vbs = volume_bucket_size
        self.n_buckets = n_buckets

    def compute(self, trades_df: pd.DataFrame) -> pd.Series:
        """
        Compute rolling VPIN from trade data.

        Args:
            trades_df: DataFrame with [price, qty, timestamp] columns.
                       Optional: is_buyer_maker for exact classification.

        Returns:
            Series of VPIN values aligned to bucket boundaries.
        """
        df = trades_df.copy()

        # Classify trades using tick rule if no maker flag
        if "is_buyer_maker" not in df.columns:
            df["direction"] = np.sign(df["price"].diff()).fillna(0)
            # Lee-Ready: use lagged midpoint if available
            df["direction"] = df["direction"].replace(0, method="ffill").fillna(1)
        else:
            df["direction"] = np.where(df["is_buyer_maker"], -1, 1)

        df["buy_volume"] = np.where(df["direction"] > 0, df["qty"], 0)
        df["sell_volume"] = np.where(df["direction"] < 0, df["qty"], 0)
        df["cumulative_volume"] = df["qty"].cumsum()

        # Assign volume buckets
        df["bucket"] = (df["cumulative_volume"] / self.vbs).astype(int)

        bucket_agg = df.groupby("bucket").agg(
            buy_vol=("buy_volume", "sum"),
            sell_vol=("sell_volume", "sum"),
            total_vol=("qty", "sum"),
            timestamp=("timestamp", "last"),
        )

        # Rolling VPIN over n_buckets
        abs_imbalance = (bucket_agg["buy_vol"] - bucket_agg["sell_vol"]).abs()
        vpin = abs_imbalance.rolling(self.n_buckets).sum() / (
            bucket_agg["total_vol"].rolling(self.n_buckets).sum()
        )

        return vpin.rename("vpin")

    def compute_single(self, buy_volume: float, sell_volume: float) -> float:
        """Single-bucket VPIN for real-time streaming."""
        total = buy_volume + sell_volume
        if total == 0:
            return 0.0
        return abs(buy_volume - sell_volume) / total


# ── Trade Classification ───────────────────────────────────────────

def tick_rule_classify(prices: pd.Series) -> pd.Series:
    """
    Classify trades as buyer- or seller-initiated using the tick rule.

    +1 = buyer-initiated (uptick or zero-uptick)
    -1 = seller-initiated (downtick or zero-downtick)

    Args:
        prices: Series of trade prices.

    Returns:
        Series of +1/-1 classifications.
    """
    diff = prices.diff()
    classification = np.sign(diff)

    # Forward-fill zeros (zero-tick rule)
    classification = classification.replace(0, np.nan).ffill().fillna(1)

    return classification.astype(int).rename("trade_direction")


def lee_ready_classify(
    trade_prices: pd.Series,
    bid_prices: pd.Series,
    ask_prices: pd.Series,
) -> pd.Series:
    """
    Lee-Ready trade classification algorithm.

    Compares trade price to midpoint, falls back to tick rule.

    Args:
        trade_prices: Trade execution prices.
        bid_prices: Best bid at time of trade.
        ask_prices: Best ask at time of trade.

    Returns:
        Series of +1 (buy) / -1 (sell) classifications.
    """
    mid = (bid_prices + ask_prices) / 2.0

    # Quote rule: above mid = buy, below = sell
    quote_class = np.where(
        trade_prices > mid, 1,
        np.where(trade_prices < mid, -1, 0)
    )

    # Fall back to tick rule for trades at midpoint
    tick_class = tick_rule_classify(trade_prices)
    result = np.where(quote_class != 0, quote_class, tick_class)

    return pd.Series(result, index=trade_prices.index, name="lr_direction")


# ── Queue Position Estimation ──────────────────────────────────────

def estimate_queue_position(
    order_price: float,
    order_qty: float,
    book_levels: List[dict],
    side: str,
) -> dict:
    """
    Estimate queue position and expected fill time.

    Args:
        order_price: Limit order price.
        order_qty: Order quantity.
        book_levels: List of {price, qty} dicts for the relevant side.
        side: 'bid' or 'ask'.

    Returns:
        Dictionary with queue_ahead, queue_behind, position_ratio, and
        estimated priority score.
    """
    queue_ahead = 0.0
    queue_behind = 0.0
    found_level = False

    for level in book_levels:
        lp = level["price"]

        if side == "bid":
            if lp > order_price:
                queue_ahead += level["qty"]
            elif lp == order_price:
                found_level = True
                # Assume worst-case: we're at the back of this level
                queue_ahead += level["qty"]
            else:
                queue_behind += level["qty"]
        else:  # ask
            if lp < order_price:
                queue_ahead += level["qty"]
            elif lp == order_price:
                found_level = True
                queue_ahead += level["qty"]
            else:
                queue_behind += level["qty"]

    total_queue = queue_ahead + queue_behind
    position_ratio = queue_ahead / total_queue if total_queue > 0 else 1.0

    return {
        "queue_ahead": queue_ahead,
        "queue_behind": queue_behind,
        "position_ratio": position_ratio,
        "at_level": found_level,
        "priority_score": 1.0 - position_ratio,  # 1.0 = front of queue
    }


# ── Trade Flow & Imbalance ─────────────────────────────────────────

def trade_flow_imbalance(trades_df: pd.DataFrame) -> pd.Series:
    """
    Calculate net trade flow imbalance (buyer − seller initiated volume).

    Args:
        trades_df: DataFrame with [qty, is_buyer_maker] columns.

    Returns:
        Series of signed imbalance values.
    """
    buy_vol = np.where(~trades_df["is_buyer_maker"], trades_df["qty"], 0)
    sell_vol = np.where(trades_df["is_buyer_maker"], trades_df["qty"], 0)
    return pd.Series(buy_vol - sell_vol, index=trades_df.index, name="trade_imbalance")


def rolling_trade_imbalance(
    trades_df: pd.DataFrame, window: int = 100
) -> pd.Series:
    """Normalized rolling trade imbalance in [-1, 1]."""
    raw = trade_flow_imbalance(trades_df)
    buy_roll = raw.clip(lower=0).rolling(window).sum()
    sell_roll = (-raw.clip(upper=0)).rolling(window).sum()
    total = buy_roll + sell_roll
    return ((buy_roll - sell_roll) / total.replace(0, np.nan)).fillna(0).rename(
        "rolling_imbalance"
    )


# ── Spread Analytics ───────────────────────────────────────────────

def effective_spread(
    trade_prices: pd.Series,
    bid_prices: pd.Series,
    ask_prices: pd.Series,
    directions: pd.Series,
) -> pd.Series:
    """
    Effective spread = 2 * direction * (trade_price - midpoint).

    Captures the actual cost of trading including queue jumping.
    """
    mid = (bid_prices + ask_prices) / 2.0
    return (2 * directions * (trade_prices - mid)).rename("effective_spread")


def realized_spread(
    trade_prices: pd.Series,
    mid_prices_future: pd.Series,
    directions: pd.Series,
) -> pd.Series:
    """
    Realized spread = 2 * direction * (trade_price - future_midpoint).

    Measures revenue to liquidity provider after adverse selection.
    """
    return (2 * directions * (trade_prices - mid_prices_future)).rename(
        "realized_spread"
    )


def price_impact(
    mid_prices_future: pd.Series,
    mid_prices_current: pd.Series,
    directions: pd.Series,
) -> pd.Series:
    """
    Price impact = direction * (future_mid - current_mid).

    Measures the permanent information content of a trade.
    """
    return (directions * (mid_prices_future - mid_prices_current)).rename(
        "price_impact"
    )


# ── Kyle's Lambda ──────────────────────────────────────────────────

def kyle_lambda(
    price_changes: pd.Series,
    signed_volume: pd.Series,
    window: int = 100,
) -> pd.Series:
    """
    Rolling estimate of Kyle's lambda (price impact coefficient).

    λ = Cov(ΔP, SignedVolume) / Var(SignedVolume)

    Higher lambda → less liquid market, more informed trading.
    """
    cov = price_changes.rolling(window).cov(signed_volume)
    var = signed_volume.rolling(window).var()
    return (cov / var.replace(0, np.nan)).fillna(0).rename("kyle_lambda")


# ── Aggregate Microstructure Features ──────────────────────────────

def compute_microstructure_features(
    quotes_df: pd.DataFrame,
    trades_df: pd.DataFrame,
    lookback: int = 100,
) -> pd.DataFrame:
    """
    Compute a comprehensive set of microstructure features.

    Args:
        quotes_df: L2 quote data with [bid_price, bid_qty, ask_price, ask_qty].
        trades_df: Trade data with [price, qty, is_buyer_maker].
        lookback: Rolling window size.

    Returns:
        DataFrame of aligned microstructure features.
    """
    features = pd.DataFrame(index=quotes_df.index)

    features["ofi"] = calculate_ofi(quotes_df)
    features["ofi_ma"] = features["ofi"].rolling(lookback).mean()
    features["ofi_std"] = features["ofi"].rolling(lookback).std()

    features["spread"] = quotes_df["ask_price"] - quotes_df["bid_price"]
    mid = (quotes_df["bid_price"] + quotes_df["ask_price"]) / 2.0
    features["spread_bps"] = (features["spread"] / mid) * 10_000

    features["bid_ask_imbalance"] = (
        (quotes_df["bid_qty"] - quotes_df["ask_qty"])
        / (quotes_df["bid_qty"] + quotes_df["ask_qty"]).replace(0, np.nan)
    ).fillna(0)

    features["microprice"] = (
        quotes_df["bid_price"] * quotes_df["ask_qty"]
        + quotes_df["ask_price"] * quotes_df["bid_qty"]
    ) / (quotes_df["bid_qty"] + quotes_df["ask_qty"]).replace(0, np.nan)

    features["mid_price_return"] = mid.pct_change()
    features["volatility"] = features["mid_price_return"].rolling(lookback).std()

    return features.fillna(0)
