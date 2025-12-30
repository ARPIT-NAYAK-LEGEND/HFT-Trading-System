import csv

class Backtester:
    def __init__(self, on_tick):
        self.on_tick = on_tick

    def run(self, path):
        with open(path) as f:
            r = csv.DictReader(f)
            for row in r:
                self.on_tick(float(row["bid"]), float(row["ask"]))
