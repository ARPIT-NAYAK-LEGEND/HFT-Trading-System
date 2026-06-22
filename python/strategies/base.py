from __future__ import annotations

import abc
from typing import Any, List

class StrategyBase(abc.ABC):
    def __init__(self, name: str, config: dict[str, Any]):
        self.name = name
        self.config = config

    @abc.abstractmethod
    async def on_tick(self, tick: dict[str, Any]) -> None:
        """Called for every market update."""
        pass

    @abc.abstractmethod
    async def on_fill(self, fill: dict[str, Any]) -> None:
        """Called when an order is filled."""
        pass

    @abc.abstractmethod
    def generate_quotes(self) -> List[dict[str, Any]]:
        """Generate current desired quotes."""
        return []
