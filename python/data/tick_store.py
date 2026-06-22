from __future__ import annotations

import pyarrow as pa
import pyarrow.parquet as pq
from pathlib import Path
from typing import List, Dict, Any
from collections import defaultdict
import datetime

class TickStore:
    def __init__(self, base_path: str | Path):
        self.base_path = Path(base_path)
        self.base_path.mkdir(parents=True, exist_ok=True)
        
        self.schema = pa.schema([
            ('timestamp', pa.int64()),
            ('symbol', pa.string()),
            ('bid_price', pa.int64()),
            ('bid_qty', pa.int64()),
            ('ask_price', pa.int64()),
            ('ask_qty', pa.int64()),
        ])
        
        self._buffers: Dict[str, List[Dict[str, Any]]] = defaultdict(list)
        self._flush_threshold = 10000

    def append(self, symbol: str, timestamp: int, bid_price: int, bid_qty: int, ask_price: int, ask_qty: int) -> None:
        """Append a tick to the in-memory buffer."""
        self._buffers[symbol].append({
            'timestamp': timestamp,
            'symbol': symbol,
            'bid_price': bid_price,
            'bid_qty': bid_qty,
            'ask_price': ask_price,
            'ask_qty': ask_qty
        })
        
        if len(self._buffers[symbol]) >= self._flush_threshold:
            self.flush(symbol)

    def flush(self, symbol: str | None = None) -> None:
        """Flush in-memory buffers to Parquet partitioned by date."""
        symbols_to_flush = [symbol] if symbol else list(self._buffers.keys())
        
        for sym in symbols_to_flush:
            buffer = self._buffers[sym]
            if not buffer:
                continue
            
            first_ts = buffer[0]['timestamp']
            dt = datetime.datetime.fromtimestamp(first_ts / 1e9, tz=datetime.timezone.utc)
            date_str = dt.strftime('%Y-%m-%d')
            
            table = pa.Table.from_pylist(buffer, schema=self.schema)
            
            partition_path = self.base_path / f"date={date_str}"
            partition_path.mkdir(parents=True, exist_ok=True)
            
            file_path = partition_path / f"{sym}.parquet"
            
            if file_path.exists():
                existing = pq.read_table(file_path)
                combined = pa.concat_tables([existing, table])
                pq.write_table(combined, file_path)
            else:
                pq.write_table(table, file_path)
                
            self._buffers[sym].clear()

    def __del__(self) -> None:
        self.flush()
