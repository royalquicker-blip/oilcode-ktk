from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException

from oilcode.clients import AssessorClient, SimClient
from oilcode.config import Settings
from oilcode.orchestrator import SessionOrchestrator
from oilcode.session_runtime import SessionRuntime
from oilcode.store import MemoryStore, RedisStore, SessionStore

settings = Settings()
settings.validate_orchestrator()
store: SessionStore = (
    MemoryStore()
    if settings.redis_url == "memory://"
    else RedisStore(settings.redis_url, settings.database_url)
)
runtime = SessionRuntime(
    store,
    SimClient(settings.sim_engine_url),
    AssessorClient(settings.assessor_url),
    settings.tick_interval_s,
)
orchestrator = SessionOrchestrator(store, runtime, settings.tick_interval_s)


@asynccontextmanager
async def lifespan(application: FastAPI):
    await store.start()
    worker_task = asyncio.create_task(orchestrator.run(), name="session-orchestrator")
    application.state.worker_task = worker_task
    yield
    await orchestrator.stop(worker_task)
    await store.close()


app = FastAPI(title="OilCode Session Orchestrator", version="0.2.0", lifespan=lifespan)


@app.get("/healthz")
async def health() -> dict[str, str]:
    worker_task = getattr(app.state, "worker_task", None)
    if worker_task is None or worker_task.done():
        raise HTTPException(status_code=503, detail="orchestrator worker is not running")
    return {"status": "ok"}


@app.get("/readyz")
async def ready() -> dict[str, str]:
    worker_task = getattr(app.state, "worker_task", None)
    if worker_task is None or worker_task.done():
        raise HTTPException(status_code=503, detail="orchestrator worker is not running")
    if not await store.healthy():
        raise HTTPException(status_code=503, detail="state store unavailable")
    return {"status": "ready"}
