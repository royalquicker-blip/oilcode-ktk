import time

from oilcode.domain import OperatorCommand, SimulationStepRequest
from oilcode.scenarios import initial_state, load_scenarios, scenario_by_id
from oilcode.simulation import simulate_step

VALUES = {
    "set_wash_water": 7,
    "set_demulsifier": 120,
    "set_feed": 700,
    "set_furnace_fuel": 30,
    "set_cooling": 110,
    "set_steam": 100,
}


def test_every_scenario_runs_without_invalid_state() -> None:
    for scenario in load_scenarios():
        state = initial_state(scenario)
        for tick in range(80):
            commands = []
            if tick % 10 == 0:
                expected = scenario.expected_actions[
                    min(tick // 10, len(scenario.expected_actions) - 1)
                ]
                commands = [
                    OperatorCommand(
                        action=expected.action,
                        value=VALUES.get(expected.action),
                    )
                ]
            response = simulate_step(
                SimulationStepRequest(scenario=scenario, state=state, dt_s=0.5, commands=commands)
            )
            state = response.state
        assert state.elapsed_s == 40
        assert 0 <= state.feed_flow_m3_h <= 1300
        assert 0.1 <= state.column_pressure_bar <= 10
        assert 20 <= state.furnace_out_temp_c <= 500


def test_obessolivanie_disturbance_triggers_quality_alarm() -> None:
    scenario = scenario_by_id("EMR-01")
    state = initial_state(scenario)
    for _ in range(160):
        state = simulate_step(SimulationStepRequest(scenario=scenario, state=state, dt_s=0.5)).state
    assert state.scenario_triggered
    assert {"SALT_HIGH", "WATER_HIGH"}.intersection(state.alarms)


def test_model_meets_subsecond_response_requirement() -> None:
    scenario = scenario_by_id("EMR-02")
    state = initial_state(scenario)
    started = time.perf_counter()
    for _ in range(1000):
        state = simulate_step(SimulationStepRequest(scenario=scenario, state=state, dt_s=0.5)).state
    assert time.perf_counter() - started < 1.0
