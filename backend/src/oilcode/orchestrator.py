from __future__ import annotations

import asyncio
import logging
from contextlib import suppress
from uuid import UUID

from oilcode.domain import SessionStatus
from oilcode.session_runtime import SessionRuntime
from oilcode.store import SessionStore

logger = logging.getLogger(__name__)


class SessionOrchestrator:
    """Advances active sessions independently of API and WebSocket clients."""

    def __init__(
        self,
        store: SessionStore,
        runtime: SessionRuntime,
        tick_interval_s: float,
        lock_ttl_ms: int = 30_000,
    ) -> None:
        self.store = store
        self.runtime = runtime
        self.tick_interval_s = tick_interval_s
        self.lock_ttl_ms = lock_ttl_ms

    async def tick_once(self) -> int:
        running_ids = [session.id for session in await self.store.list_running()]
        results = await asyncio.gather(
            *(self._tick_session(session_id) for session_id in running_ids)
        )
        return sum(results)

    async def _tick_session(self, session_id: UUID) -> int:
        token = await self.store.acquire_tick_lock(session_id, self.lock_ttl_ms)
        if token is None:
            return 0
        try:
            # Reload after acquiring the lock so discovery cannot leave us with
            # a stale snapshot when another command or worker ran first.
            session = await self.store.get(session_id)
            if session is None or session.status != SessionStatus.RUNNING:
                return 0
            await self.runtime.step(session)
            return 1
        except Exception:
            logger.exception("session tick failed", extra={"session_id": str(session_id)})
            return 0
        finally:
            await self.store.release_tick_lock(session_id, token)

    async def run(self) -> None:
        while True:
            started_at = asyncio.get_running_loop().time()
            await self.tick_once()
            elapsed = asyncio.get_running_loop().time() - started_at
            await asyncio.sleep(max(0, self.tick_interval_s - elapsed))

    async def stop(self, task: asyncio.Task[None]) -> None:
        task.cancel()
        with suppress(asyncio.CancelledError):
            await task
