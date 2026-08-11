from collections import Counter

from oilcode.domain import ProcessState, ScenarioKind
from oilcode.scenarios import initial_state, load_scenarios


def test_required_scenario_coverage() -> None:
    scenarios = load_scenarios()
    counts = Counter(item.kind for item in scenarios)
    assert len(scenarios) == 15
    assert counts[ScenarioKind.NORMAL] >= 5
    assert counts[ScenarioKind.EMERGENCY] >= 10


def test_scenarios_have_executable_acceptance_data() -> None:
    for scenario in load_scenarios():
        assert scenario.expected_actions
        assert scenario.source_ref
        assert len({item.action for item in scenario.expected_actions}) == len(
            scenario.expected_actions
        )
        assert isinstance(initial_state(scenario), ProcessState)
