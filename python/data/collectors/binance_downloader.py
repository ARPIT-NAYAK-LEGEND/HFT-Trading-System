from __future__ import annotations

import requests
from pathlib import Path
from typing import Optional

class BinanceDownloader:
    BASE_URL = "https://data.binance.vision/data/spot/daily"

    def __init__(self, data_dir: str | Path):
        self.data_dir = Path(data_dir)
        self.data_dir.mkdir(parents=True, exist_ok=True)

    def download_trades(self, symbol: str, date: str) -> Optional[Path]:
        """Download daily trades from Binance Vision. date format: YYYY-MM-DD"""
        url = f"{self.BASE_URL}/trades/{symbol}/{symbol}-trades-{date}.zip"
        dest_path = self.data_dir / f"{symbol}-trades-{date}.zip"
        
        if dest_path.exists():
            print(f"File {dest_path} already exists. Skipping download.")
            return dest_path
            
        print(f"Downloading {url}...")
        response = requests.get(url, stream=True)
        if response.status_code == 200:
            with open(dest_path, "wb") as f:
                for chunk in response.iter_content(chunk_size=8192):
                    f.write(chunk)
            print(f"Downloaded to {dest_path}")
            return dest_path
        else:
            print(f"Failed to download {symbol} data for {date}: HTTP {response.status_code}")
            return None

if __name__ == "__main__":
    import sys
    if len(sys.argv) == 3:
        symbol = sys.argv[1]
        date = sys.argv[2]
        downloader = BinanceDownloader("data/raw")
        downloader.download_trades(symbol, date)
