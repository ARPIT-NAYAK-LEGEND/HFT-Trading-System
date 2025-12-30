import matplotlib.pyplot as plt
import numpy as np

def show_dashboard(a):
    plt.figure()
    plt.plot(a.pnl)
    plt.title("PnL Curve")
    plt.grid()
    plt.show()

    pnl = np.array(a.pnl)
    peak = np.maximum.accumulate(pnl)
    dd = pnl - peak

    plt.figure()
    plt.plot(dd)
    plt.title("Drawdown")
    plt.grid()
    plt.show()

    plt.figure()
    plt.hist(a.latency, bins=30)
    plt.title("Latency (ns)")
    plt.show()

    plt.figure()
    plt.scatter(a.vol, a.spread, s=5)
    plt.title("Spread vs Volatility")
    plt.xlabel("Volatility")
    plt.ylabel("Spread")
    plt.show()
