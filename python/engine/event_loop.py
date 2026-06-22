from __future__ import annotations

import asyncio
import signal
import logging
import time
from typing import Callable, Coroutine, Any, List, Optional

logger = logging.getLogger(__name__)


class ComponentRegistry:
    """Tracks registered components and their health."""

    def __init__(self) -> None:
        self._components: dict[str, Any] = {}
        self._health_checkers: dict[str, Callable[[], bool]] = {}

    def register(
        self,
        name: str,
        component: Any,
        health_fn: Optional[Callable[[], bool]] = None,
    ) -> None:
        self._components[name] = component
        if health_fn:
            self._health_checkers[name] = health_fn
        logger.info("Registered component: %s", name)

    def get(self, name: str) -> Optional[Any]:
        return self._components.get(name)

    def check_health(self) -> dict[str, bool]:
        return {
            name: fn()
            for name, fn in self._health_checkers.items()
        }

    def all_healthy(self) -> bool:
        return all(self.check_health().values())


class EventLoop:
    """
    Core async event loop for HFT orchestration.

    Responsibilities:
    - Component lifecycle management (start / stop ordering)
    - Graceful shutdown on SIGTERM / SIGINT
    - Periodic health-check coroutine with configurable interval
    - Task supervision: logs and optionally restarts failed tasks
    """

    def __init__(self, health_check_interval: float = 5.0) -> None:
        self._loop = asyncio.new_event_loop()
        asyncio.set_event_loop(self._loop)
        self._tasks: List[asyncio.Task] = []
        self._running = False
        self._registry = ComponentRegistry()
        self._health_check_interval = health_check_interval
        self._shutdown_callbacks: List[Callable[[], None]] = []

    # ─── Component Registry ────────────────────────────────────────

    def register_component(
        self,
        name: str,
        component: Any,
        health_fn: Optional[Callable[[], bool]] = None,
    ) -> None:
        self._registry.register(name, component, health_fn)

    def get_component(self, name: str) -> Optional[Any]:
        return self._registry.get(name)

    # ─── Shutdown ──────────────────────────────────────────────────

    def add_shutdown_callback(self, cb: Callable[[], None]) -> None:
        """Register a callback invoked on graceful shutdown."""
        self._shutdown_callbacks.append(cb)

    def _install_signal_handlers(self) -> None:
        """Install SIGTERM and SIGINT handlers for graceful shutdown."""
        for sig in (signal.SIGTERM, signal.SIGINT):
            self._loop.add_signal_handler(
                sig,
                lambda s=sig: self._loop.create_task(self._shutdown(s)),
            )

    async def _shutdown(self, sig: signal.Signals) -> None:
        logger.info("Received %s — initiating graceful shutdown...", sig.name)
        self._running = False

        # Cancel all tasks
        for task in self._tasks:
            if not task.done():
                task.cancel()

        # Await cancellation
        await asyncio.gather(*self._tasks, return_exceptions=True)

        # Run shutdown callbacks in order
        for cb in reversed(self._shutdown_callbacks):
            try:
                cb()
            except Exception as exc:
                logger.error("Shutdown callback error: %s", exc)

        self._loop.stop()
        logger.info("Shutdown complete.")

    # ─── Task Management ───────────────────────────────────────────

    def add_task(self, coro: Coroutine) -> asyncio.Task:
        """Schedule a coroutine on the event loop."""
        task = self._loop.create_task(coro)
        self._tasks.append(task)
        return task

    def add_supervised_task(
        self,
        coro_factory: Callable[[], Coroutine],
        name: str,
        restart_on_failure: bool = False,
        max_restarts: int = 3,
    ) -> asyncio.Task:
        """
        Schedule a supervised coroutine. Optionally restarts on failure.
        """
        restart_count = 0

        async def _supervised() -> None:
            nonlocal restart_count
            while True:
                try:
                    await coro_factory()
                    break  # Completed normally
                except asyncio.CancelledError:
                    raise
                except Exception as exc:
                    logger.error("Task '%s' failed: %s", name, exc, exc_info=True)
                    if restart_on_failure and restart_count < max_restarts:
                        restart_count += 1
                        wait = 2 ** restart_count
                        logger.warning(
                            "Restarting '%s' (attempt %d/%d) in %ds",
                            name, restart_count, max_restarts, wait,
                        )
                        await asyncio.sleep(wait)
                    else:
                        break

        task = self._loop.create_task(_supervised(), name=name)
        self._tasks.append(task)
        return task

    # ─── Health Check ──────────────────────────────────────────────

    async def _health_check_loop(self) -> None:
        """Periodically log component health status."""
        while self._running:
            await asyncio.sleep(self._health_check_interval)
            try:
                health = self._registry.check_health()
                if health:
                    unhealthy = [k for k, v in health.items() if not v]
                    if unhealthy:
                        logger.warning("Unhealthy components: %s", unhealthy)
                    else:
                        logger.debug("All %d components healthy.", len(health))
            except Exception as exc:
                logger.error("Health check error: %s", exc)

    # ─── Run ───────────────────────────────────────────────────────

    def run(self) -> None:
        """Run the event loop until all tasks complete or shutdown is requested."""
        self._running = True
        self._install_signal_handlers()

        # Start health check as a background task
        self._loop.create_task(self._health_check_loop())

        try:
            self._loop.run_until_complete(asyncio.gather(*self._tasks, return_exceptions=True))
        except Exception as exc:
            logger.error("Event loop error: %s", exc, exc_info=True)
        finally:
            self._running = False
            pending = [t for t in asyncio.all_tasks(self._loop) if not t.done()]
            if pending:
                self._loop.run_until_complete(asyncio.gather(*pending, return_exceptions=True))
            self._loop.close()

    def stop(self) -> None:
        """Request event loop stop (thread-safe)."""
        if self._running and not self._loop.is_closed():
            self._loop.call_soon_threadsafe(
                self._loop.create_task,
                self._shutdown(signal.SIGTERM),
            )
