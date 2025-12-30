import numpy as np
from collections import deque

class MarketMaker:
    def __init__(self, base_spread=1.0, vol_window=30, inv_skew=0.15):
        self.base_spread = base_spread
        self.inv_skew = inv_skew
        self.mid_prices = deque(maxlen=vol_window)

    def volatility(self):
        if len(self.mid_prices) < 5:
            return 0.0
        returns = np.diff(np.log(np.array(self.mid_prices)))
        return np.std(returns)

    def quote(self, mid, position):
        if mid <= 0:
            return None, None, None

        self.mid_prices.append(mid)
        vol = self.volatility()

        spread = self.base_spread * (1 + 5 * vol)
        skew = self.inv_skew * position

        bid = mid - spread / 2 - skew
        ask = mid + spread / 2 - skew

        return bid, ask, spread
