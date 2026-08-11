import asyncio

from oilcode.clients import AssessorClient, SimClient
from oilcode.domain import (
    SessionStatus,
    SimulationStepRequest,
    SimulationStepResponse,
    TrainingSession,
)
from oilcode.orchestrator import SessionOrchestrator
from oilcode.scenarios import initial_state, scenario_by_id
from oilcode.session_runtime import SessionRuntime
from oilcode.simulation import simulate_step
from oilcode.store import MemoryStore


def _running_session(scenario_id: str = "EMR-01") -> TrainingSession:
    scenario = scenario_by_id(scenario_id)
    return TrainingSession(
        scenario_id=scenario.id,
        trainee_id="operator",
        instructor_id="instructor",
        status=SessionStatus.RUNNING,
        state=initial_state(scenario),
    )


async def test_orchestrator_advances_running_session_without_websocket() -> None:
    store = MemoryStore()
    runtime = SessionRuntime(store, SimClient("local://"), AssessorClient("local://"), 0.5)
    orchestrator = SessionOrchestrator(store, runtime, 0.5)
    session = _running_session()
    await store.save(session)

    ticks = await orchestrator.tick_once()

    updated = await store.get(session.id)
    assert ticks == 1
    assert updated is not None
    assert updated.state.elapsed_s == 0.5


async def test_orchestrator_does_not_advance_paused_session() -> None:
    store = MemoryStore()
    runtime = SessionRuntime(store, SimClient("local://"), AssessorClient("local://"), 0.5)
    orchestrator = SessionOrchestrator(store, runtime, 0.5)
    session = _running_session()
    session.status = SessionStatus.PAUSED
    await store.save(session)

    ticks = await orchestrator.tick_once()

    updated = await store.get(session.id)
    assert ticks == 0
    assert updated is not None
    assert updated.state.elapsed_s == 0


class BlockingSimClient(SimClient):
    def __init__(self) -> None:
        super().__init__("local://")
        self.entered = asyncio.Event()
        self.release = asyncio.Event()

    async def step(self, request: SimulationStepRequest) -> SimulationStepResponse:
        self.entered.set()
        await self.release.wait()
        return simulate_step(request)


class FlakySimClient(SimClient):
    def __init__(self) -> None:
        super().__init__("local://")
        self.failed = False

    async def step(self, request: SimulationStepRequest) -> SimulationStepResponse:
        if not self.failed:
            self.failed = True
            raise RuntimeError("temporary simulator failure")
        return simulate_step(request)


async def test_tick_lock_prevents_two_workers_from_advancing_same_snapshot() -> None:
    store = MemoryStore()
    sim_client = BlockingSimClient()
    runtime = SessionRuntime(store, sim_client, AssessorClient("local://"), 0.5)
    first = SessionOrchestrator(store, runtime, 0.5)
    second = SessionOrchestrator(store, runtime, 0.5)
    session = _running_session()
    await store.save(session)

    first_tick = asyncio.create_task(first.tick_once())
    await sim_client.entered.wait()
    second_ticks = await second.tick_once()
    sim_client.release.set()
    first_ticks = await first_tick

    updated = await store.get(session.id)
    assert first_ticks == 1
    assert second_ticks == 0
    assert updated is not None
    assert updated.state.elapsed_s == 0.5


async def test_transient_tick_failure_releases_lock_for_next_cycle() -> None:
    store = MemoryStore()
    runtime = SessionRuntime(store, FlakySimClient(), AssessorClient("local://"), 0.5)
    orchestrator = SessionOrchestrator(store, runtime, 0.5)
    session = _running_session()
    await store.save(session)

    failed_ticks = await orchestrator.tick_once()
    recovered_ticks = await orchestrator.tick_once()

    updated = await store.get(session.id)
    assert failed_ticks == 0
    assert recovered_ticks == 1
    assert updated is not None
    assert updated.state.elapsed_s == 0.5
