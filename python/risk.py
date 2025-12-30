class RiskManager:
    def __init__(self, max_pos=10, max_loss=1000):
        self.position = 0
        self.cash = 0.0
        self.max_pos = max_pos
        self.max_loss = max_loss
        self.enabled = True

    def on_fill(self, side, price, qty=1):
        if side == "BUY":
            self.position += qty
            self.cash -= price * qty
        else:
            self.position -= qty
            self.cash += price * qty

    def pnl(self, mid):
        return self.cash + self.position * mid

    def check(self, mid):
        if abs(self.position) > self.max_pos:
            self.enabled = False
        if self.pnl(mid) < -self.max_loss:
            self.enabled = False
        return self.enabled
