from __future__ import annotations

from prometheus_client import Counter, Histogram, Gauge, start_http_server

class Metrics:
    def __init__(self, port: int = 9090):
        # Latency metrics
        self.tick_to_trade_latency = Histogram(
            "hft_tick_to_trade_ns",
            "Latency from market tick to trade execution (ns)",
            buckets=[100, 500, 1000, 5000, 10000, 50000, 100000, 500000]
        )
        self.model_inference_latency = Histogram(
            "hft_model_inference_ms",
            "Latency of ML model predictions (ms)",
            buckets=[0.1, 0.5, 1.0, 5.0, 10.0, 50.0]
        )
        
        # Trading metrics
        self.orders_placed = Counter("hft_orders_placed_total", "Total orders placed", ["symbol", "side"])
        self.orders_filled = Counter("hft_orders_filled_total", "Total orders filled", ["symbol", "side"])
        self.volume_traded = Counter("hft_volume_traded_total", "Total volume traded", ["symbol"])
        
        # Risk metrics
        self.current_position = Gauge("hft_position_current", "Current open position", ["symbol"])
        self.unrealized_pnl = Gauge("hft_pnl_unrealized", "Unrealized PnL", ["symbol"])
        self.realized_pnl = Gauge("hft_pnl_realized", "Realized PnL", ["symbol"])
        
        # System metrics
        self.market_ticks_processed = Counter("hft_market_ticks_total", "Market ticks processed", ["symbol"])
        self.active_connections = Gauge("hft_active_connections", "Active exchange connections")

        try:
            start_http_server(port)
        except OSError as e:
            # Port might be already in use during testing, handle gracefully
            pass

_metrics_instance = None

def get_metrics(port: int = 9090) -> Metrics:
    global _metrics_instance
    if _metrics_instance is None:
        _metrics_instance = Metrics(port)
    return _metrics_instance
