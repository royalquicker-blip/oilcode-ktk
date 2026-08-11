from __future__ import annotations

import json
from functools import lru_cache
from importlib.resources import files

from oilcode.domain import ProcessState, Scenario

_published_scenarios: dict[str, Scenario] = {}


@lru_cache(maxsize=1)
def load_scenarios() -> tuple[Scenario, ...]:
    payload = json.loads(
        files("oilcode").joinpath("data/scenarios.json").read_text(encoding="utf-8")
    )
    scenarios = tuple(Scenario.model_validate(item) for item in payload)
    ids = [scenario.id for scenario in scenarios]
    if len(ids) != len(set(ids)):
        raise ValueError("scenario IDs must be unique")
    return scenarios


def scenario_by_id(scenario_id: str) -> Scenario:
    if scenario_id in _published_scenarios:
        return _published_scenarios[scenario_id]
    try:
        return next(item for item in load_scenarios() if item.id == scenario_id)
    except StopIteration as exc:
        raise KeyError(f"unknown scenario: {scenario_id}") from exc


def register_scenario(scenario: Scenario) -> None:
    if any(item.id == scenario.id for item in load_scenarios()):
        raise ValueError(f"scenario ID already exists: {scenario.id}")
    _published_scenarios[scenario.id] = scenario


def all_scenarios() -> tuple[Scenario, ...]:
    return (*load_scenarios(), *_published_scenarios.values())


def initial_state(scenario: Scenario) -> ProcessState:
    state = ProcessState()
    return state.model_copy(update=scenario.initial_overrides)
