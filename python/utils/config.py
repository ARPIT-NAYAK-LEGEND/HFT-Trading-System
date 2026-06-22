from __future__ import annotations

import yaml
from pathlib import Path
from pydantic import BaseModel, Field
from typing import List, Dict, Any, Optional

class SystemConfig(BaseModel):
    mode: str = "LIVE"
    log_level: str = "INFO"

class ExchangeConfig(BaseModel):
    name: str
    symbols: List[str]
    ws_url: str

class CppCoreConfig(BaseModel):
    ring_buffer_size: int
    shm_region: str
    pin_threads: bool = False
    cpu_cores: List[int] = Field(default_factory=list)

class StrategyConfig(BaseModel):
    name: str
    params: Dict[str, Any]

class RiskConfig(BaseModel):
    max_position: float
    max_notional: float
    max_drawdown: float
    daily_loss_limit: float
    order_rate_limit: int
    stale_data_timeout_ms: int

class ModelConfig(BaseModel):
    enabled: bool
    model_path: str
    threshold: Optional[float] = None

class MLConfig(BaseModel):
    enabled: bool
    models: Dict[str, ModelConfig]

class DataConfig(BaseModel):
    tick_store_path: str
    feature_store_path: str
    trade_log_path: str

class ObservabilityConfig(BaseModel):
    metrics_port: int
    log_path: str
    prometheus_retention: str

class AppConfig(BaseModel):
    system: SystemConfig
    exchange: ExchangeConfig
    cpp_core: CppCoreConfig
    strategy: StrategyConfig
    risk: RiskConfig
    ml: MLConfig
    data: DataConfig
    observability: ObservabilityConfig

def load_config(path: str | Path) -> AppConfig:
    """Load and validate configuration from YAML."""
    with open(path, "r") as f:
        data = yaml.safe_load(f)
    return AppConfig(**data)
