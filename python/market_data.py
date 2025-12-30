import json
import websocket

class BinanceFeed:
    def __init__(self, symbol, callback):
        self.symbol = symbol.lower()
        self.callback = callback

    def start(self):
        url = f"wss://stream.binance.com:9443/ws/{self.symbol}@bookTicker"
        ws = websocket.WebSocketApp(url, on_message=self.on_message)
        ws.run_forever()

    def on_message(self, ws, msg):
        data = json.loads(msg)
        self.callback(float(data["b"]), float(data["a"]))
