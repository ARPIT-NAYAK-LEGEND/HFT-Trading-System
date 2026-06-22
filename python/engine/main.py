from __future__ import annotations

import argparse
import asyncio
import logging
import signal as signal_module
import sys
from pathlib import Path
from typing import Optional

logger = logging.getLogger(__name__)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="HFT Trading System v2.0",
        formatter_class=argparse.ArgumentDefaultsHelpFormatter,
    )
    parser.add_argument("--config", type=str, required=True, help="Path to config.yaml")
    parser.add_argument("--mode", type=str, default=None,
                        choices=["LIVE", "BACKTEST", "RESEARCH"],
                        help="Override mode from config")
    parser.add_argument("--symbol", type=str, default=None, help="Override symbol (BACKTEST)")
    parser.add_argument("--date", type=str, default=None, help="Backtest date YYYY-MM-DD")
    parser.add_argument("--date-end", type=str, default=None, help="Backtest end date YYYY-MM-DD")
    return parser.parse_args()


def build_strategy(name: str, params: dict, risk_manager=None, spread_optimizer=None):
    """Factory: instantiate the correct strategy class from config name."""
    if name == "adaptive_market_maker":
        from python.strategies.market_maker import AdaptiveMarketMaker
        strat = AdaptiveMarketMaker(params)
        if spread_optimizer:
            strat.set_spread_optimizer(spread_optimizer)
        return strat
    elif name == "stat_arb":
        from python.strategies.stat_arb import StatArb
        return StatArb(params)
    elif name == "momentum":
        from python.strategies.momentum import MomentumStrategy
        return MomentumStrategy(params)
    else:
        raise ValueError(f"Unknown strategy: {name}")


def main() -> None:
    args = parse_args()

    # ── Config & Logging ──────────────────────────────────────────
    from python.utils.config import load_config
    from python.utils.logging import setup_logging

    config = load_config(args.config)
    log_path = Path(config.observability.log_path) / "system.log"
    setup_logging(config.system.log_level, log_path)
    logger.info("HFT System v2.0 starting", extra={"config": args.config})

    mode = (args.mode or config.system.mode).upper()

    # ── Metrics server ────────────────────────────────────────────
    from python.utils.metrics import get_metrics
    metrics = get_metrics(config.observability.metrics_port)
    logger.info("Prometheus metrics on port %d", config.observability.metrics_port)

    # ── Risk Manager ──────────────────────────────────────────────
    from python.risk.risk_manager import RiskManager
    from python.risk.kill_switch import KillSwitch
    risk_manager = RiskManager(config.risk)

    # ── Strategy ──────────────────────────────────────────────────
    spread_optimizer = None
    if config.ml.enabled:
        ml_cfg = config.ml.models.get("spread_optimizer")
        if ml_cfg and ml_cfg.enabled:
            model_path = Path(ml_cfg.model_path)
            if model_path.exists():
                from python.ml.spread_optimizer import SpreadOptimizer
                spread_optimizer = SpreadOptimizer(str(model_path))
                logger.info("Loaded spread optimizer from %s", model_path)

    strategy = build_strategy(config.strategy.name, config.strategy.params, risk_manager, spread_optimizer)

    # ── Kill Switch ───────────────────────────────────────────────
    def on_kill():
        logger.critical("KILL SWITCH TRIGGERED — halting all operations")
        sys.exit(1)

    kill_switch = KillSwitch(
        max_drawdown=config.risk.max_drawdown,
        stale_data_ms=config.risk.stale_data_timeout_ms,
        on_trigger=on_kill,
    )

    # ══════════════════════════════════════════════════════════════
    # LIVE MODE
    # ══════════════════════════════════════════════════════════════
    if mode == "LIVE":
        logger.info("Initializing LIVE mode...")
        from python.engine.event_loop import EventLoop

        loop = EventLoop(health_check_interval=5.0)

        # ── Try loading C++ core ──────────────────────────────────
        try:
            sys.path.insert(0, str(Path("build")))
            import cppcore  # type: ignore[import]
            order_book = cppcore.OrderBook(25)
            matching_engine = cppcore.MatchingEngine()
            execution_engine = cppcore.ExecutionEngine(matching_engine)
            logger.info("C++ core loaded successfully (nanobind)")
            use_cpp = True
        except ImportError:
            logger.warning("C++ core not available — using Python fallback")
            use_cpp = False
            order_book = None
            matching_engine = None
            execution_engine = None

        loop.register_component("risk_manager", risk_manager)
        loop.register_component("kill_switch", kill_switch,
                                health_fn=lambda: not kill_switch.triggered)
        loop.register_component("strategy", strategy)

        if use_cpp:
            loop.register_component("order_book", order_book)
            loop.register_component("execution_engine", execution_engine)

        # ── Gateway connection coroutine ──────────────────────────
        async def run_gateway() -> None:
            import websockets  # type: ignore[import]
            import json

            symbols = config.exchange.symbols
            ws_url = config.exchange.ws_url
            streams = "/".join(f"{s.lower()}@bookTicker" for s in symbols)
            uri = f"{ws_url}/{streams}"

            logger.info("Connecting to %s", uri)
            async for ws in websockets.connect(uri, ping_interval=20, ping_timeout=10):
                try:
                    async for raw in ws:
                        kill_switch.ping_data()
                        msg = json.loads(raw)
                        symbol = msg.get("s", "")
                        bid_p = int(float(msg.get("b", 0)) * 1e8)
                        bid_q = int(float(msg.get("B", 0)) * 1e8)
                        ask_p = int(float(msg.get("a", 0)) * 1e8)
                        ask_q = int(float(msg.get("A", 0)) * 1e8)
                        ts = int(msg.get("T", 0)) * 1_000_000  # ms → ns

                        tick = {
                            "symbol": symbol,
                            "bid_price": bid_p, "bid_qty": bid_q,
                            "ask_price": ask_p, "ask_qty": ask_q,
                            "timestamp": ts,
                        }

                        # Update C++ order book if available
                        if use_cpp and order_book:
                            order_book.update_bid(bid_p, bid_q)
                            order_book.update_ask(ask_p, ask_q)

                        metrics.market_ticks_processed.labels(symbol=symbol).inc()
                        await strategy.on_tick(tick)
                        kill_switch.check_health()

                        quotes = strategy.generate_quotes()
                        for q in quotes:
                            sym = q.get("symbol", symbol)
                            price = int(q["price"] * 1e8)
                            qty = int(q["qty"] * 1e8)
                            if risk_manager.check_pre_trade(sym, q["qty"], q["price"]):
                                metrics.orders_placed.labels(symbol=sym, side=q["side"]).inc()
                                if use_cpp and execution_engine:
                                    order = cppcore.Order()
                                    order.price = price
                                    order.qty = qty
                                    order.side = (cppcore.Side.BID if q["side"] == "BID"
                                                  else cppcore.Side.ASK)
                                    execution_engine.place_order(order)

                except websockets.ConnectionClosed:
                    logger.warning("WebSocket disconnected — reconnecting...")
                    continue

        async def health_monitor() -> None:
            while True:
                await asyncio.sleep(1.0)
                kill_switch.check_health()

        loop.add_supervised_task(run_gateway, "gateway", restart_on_failure=True, max_restarts=10)
        loop.add_task(health_monitor())
        loop.add_shutdown_callback(lambda: logger.info("Shutdown: flushing data..."))

        logger.info("Event loop running — waiting for market data...")
        loop.run()

    # ══════════════════════════════════════════════════════════════
    # BACKTEST MODE
    # ══════════════════════════════════════════════════════════════
    elif mode == "BACKTEST":
        logger.info("Initializing BACKTEST mode...")
        from python.engine.backtest_engine import BacktestEngine
        import datetime

        data_path = config.data.tick_store_path
        bt_engine = BacktestEngine(data_path, speed_multiplier=0.0)
        bt_engine.set_strategy(strategy)
        bt_engine.set_risk_manager(risk_manager)

        symbols = [args.symbol] if args.symbol else config.exchange.symbols
        start_date = args.date or datetime.date.today().strftime("%Y-%m-%d")
        end_date = args.date_end or start_date

        async def run_backtest() -> None:
            current = datetime.date.fromisoformat(start_date)
            end = datetime.date.fromisoformat(end_date)
            all_stats = []
            while current <= end:
                date_str = current.strftime("%Y-%m-%d")
                for sym in symbols:
                    logger.info("Backtesting %s %s", sym, date_str)
                    stats = await bt_engine.run(sym, date_str)
                    all_stats.append((sym, date_str, stats.summary()))
                current += datetime.timedelta(days=1)

            # Print summary table
            print("\n" + "=" * 70)
            print("BACKTEST RESULTS")
            print("=" * 70)
            for sym, date, summary in all_stats:
                print(f"\n  {sym} @ {date}")
                for k, v in summary.items():
                    print(f"    {k:30s} = {v}")
            print("=" * 70)

        asyncio.run(run_backtest())

    # ══════════════════════════════════════════════════════════════
    # RESEARCH MODE
    # ══════════════════════════════════════════════════════════════
    elif mode == "RESEARCH":
        logger.info("RESEARCH mode — launch Jupyter: jupyter lab notebooks/")
        print("\n  Run: jupyter lab notebooks/\n")

    else:
        logger.error("Unknown mode: %s", mode)
        sys.exit(1)

    logger.info("System shutdown complete.")


if __name__ == "__main__":
    main()
