import numpy as np

class Analytics:
    def __init__(self):
        self.pnl = []
        self.latency = []
        self.spread = []
        self.vol = []

    def record(self, pnl, latency, spread, vol):
        self.pnl.append(pnl)
        self.latency.append(latency)
        self.spread.append(spread)
        self.vol.append(vol)

    def sharpe(self):
        if len(self.pnl) < 2:
            return 0.0
        r = np.diff(self.pnl)
        return float(np.mean(r) / np.std(r)) if np.std(r) else 0.0

    def max_drawdown(self):
        if not self.pnl:
            return 0.0
        pnl = np.array(self.pnl)
        peak = np.maximum.accumulate(pnl)
        dd = pnl - peak
        return float(dd.min())