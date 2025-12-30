import random
import json
import os
import tempfile
from cppcore import OrderBook, ExecutionEngine
from strategy import MarketMaker
from risk import RiskManager
from analytics import Analytics
from dashboard import show_dashboard
from backtest import Backtester
from market_data import BinanceFeed

stats = Analytics()
MODE = "LIVE"   # "LIVE" or "BACKTEST"

order_book = OrderBook()
engine = ExecutionEngine()
strategy = MarketMaker()
risk = RiskManager()
stats = Analytics()

STATE_FILE = "../shared_state.json"

def write_state(stats, risk):
    state = {
        "pnl": stats.pnl[-200:],
        "latency": stats.latency[-200:],
        "spread": stats.spread[-200:],
        "vol": stats.vol[-200:],
        "position": risk.position,
        "cash": risk.cash
    }
    dir_name = os.path.dirname(STATE_FILE) or "."
    with tempfile.NamedTemporaryFile(
        mode="w",
        dir=dir_name,
        delete=False
    ) as tmp:
        json.dump(state, tmp)
        tmp.flush()
        os.fsync(tmp.fileno())
        temp_name = tmp.name

    os.replace(temp_name, STATE_FILE)


def on_tick(bid, ask):
    order_book.update_bid(bid)
    order_book.update_ask(ask)
    mid = order_book.mid_price()

    if mid == 0 or not risk.check(mid):
        return

    bid_q, ask_q, spread = strategy.quote(mid, risk.position)

    # realistic probabilistic fills
    if random.random() < 0.07:
        risk.on_fill("BUY", bid_q)

    if random.random() < 0.07:
        risk.on_fill("SELL", ask_q)

    pnl = risk.pnl(mid)
    latency = engine.execute()
    vol = strategy.volatility()

    stats.record(pnl, latency, spread, vol)

    print(
        f"Mid={mid:.2f} "
        f"Pos={risk.position} "
        f"Cash={risk.cash:.2f} "
        f"PnL={pnl:.2f} "
        f"Lat={latency}ns"
    )
    write_state(stats, risk)


if __name__ == "__main__":
    if MODE == "LIVE":
        BinanceFeed("btcusdt", on_tick).start()
    else:
        Backtester(on_tick).run("../data/sample_ticks.csv")
        print("Sharpe:", stats.sharpe())
        print("Max DD:", stats.max_drawdown())
        show_dashboard(stats)