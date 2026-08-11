from __future__ import annotations

from collections import defaultdict

from oilcode.analytics import performance_metrics
from oilcode.domain import (
    AssessmentReport,
    AssessmentRequest,
    CompetencyScore,
    ExpectedAction,
    ProcessState,
    ScenarioKind,
    SessionEvent,
)

_ACTION_STATE_FIELDS = {
    "set_feed": "feed_flow_m3_h",
    "set_furnace_fuel": "furnace_fuel_pct",
    "set_wash_water": "wash_water_pct",
    "set_demulsifier": "demulsifier_pct",
    "set_cooling": "cooling_pct",
    "set_steam": "steam_pct",
}


def _initial_state(request: AssessmentRequest) -> ProcessState:
    return ProcessState().model_copy(update=request.scenario.initial_overrides)


def _value_issue(
    expected: ExpectedAction,
    event: SessionEvent,
    initial: ProcessState,
) -> str | None:
    if expected.direction is None and expected.min_value is None and expected.max_value is None:
        return None
    if not isinstance(event.value, (int, float)):
        return "не задано требуемое значение"
    value = float(event.value)
    state_field = _ACTION_STATE_FIELDS.get(expected.action)
    baseline = getattr(initial, state_field, None) if state_field else None
    if expected.direction and isinstance(baseline, (int, float)):
        if expected.direction == "increase" and value <= float(baseline):
            return f"значение {value:g} не увеличивает параметр относительно {baseline:g}"
        if expected.direction == "decrease" and value >= float(baseline):
            return f"значение {value:g} не уменьшает параметр относительно {baseline:g}"
    if expected.min_value is not None and value < expected.min_value:
        return f"значение {value:g} ниже эффективного минимума {expected.min_value:g}"
    if expected.max_value is not None and value > expected.max_value:
        return f"значение {value:g} выше эффективного максимума {expected.max_value:g}"
    return None


def expected_action_result(
    scenario,
    expected: ExpectedAction,
    events: list[SessionEvent],
) -> tuple[SessionEvent | None, int, str | None]:
    initial = ProcessState().model_copy(update=scenario.initial_overrides)
    candidates = [
        (index, event) for index, event in enumerate(events) if event.action == expected.action
    ]
    if not candidates:
        return None, -1, "действие пропущено"
    last_issue = None
    for index, event in candidates:
        last_issue = _value_issue(expected, event, initial)
        if last_issue is None:
            return event, index, None
    return candidates[-1][1], candidates[-1][0], last_issue


def _expanded_actions(request: AssessmentRequest) -> set[str]:
    actions = {event.action for event in request.events}
    initial = _initial_state(request)
    for event in request.events:
        state_field = _ACTION_STATE_FIELDS.get(event.action)
        baseline = getattr(initial, state_field, None) if state_field else None
        if isinstance(baseline, (int, float)) and isinstance(event.value, (int, float)):
            direction = "increase" if float(event.value) > baseline else "decrease"
            actions.add(f"{event.action}:{direction}")

    event_positions = {event.action: index for index, event in enumerate(request.events)}
    if (
        "start_backup_pump" in event_positions
        and event_positions.get("stop_feed_pump", len(request.events))
        > event_positions["start_backup_pump"]
    ):
        actions.add("start_backup_pump:before_stop")
    return actions


def _outcome_result(request: AssessmentRequest) -> tuple[list[str], float]:
    errors: list[str] = []
    state = request.final_state
    initial = _initial_state(request)
    satisfied_count = 0
    for field, target in request.scenario.success_conditions.items():
        actual = getattr(state, field, None)
        if isinstance(target, bool):
            satisfied = actual is target
        elif isinstance(actual, (int, float)):
            satisfied = float(actual) <= float(target)
        else:
            satisfied = False
        if satisfied:
            satisfied_count += 1
            continue
        errors.append(f"Не достигнуто целевое состояние: {field} ≤/== {target}")
        initial_value = getattr(initial, field, None)
        if (
            isinstance(actual, (int, float))
            and isinstance(initial_value, (int, float))
            and float(actual) > float(initial_value)
        ):
            errors.append(f"Результат ухудшен: {field} изменился с {initial_value:g} до {actual:g}")
    total = len(request.scenario.success_conditions)
    return errors, (100.0 * satisfied_count / total if total else 100.0)


def assess(request: AssessmentRequest) -> AssessmentReport:
    detected_errors: list[str] = []
    feedback: list[str] = []
    competency_points: dict[str, list[float]] = defaultdict(list)
    procedure_points: list[float] = []
    value_points: list[float] = []
    previous_index = -1

    for expected in request.scenario.expected_actions:
        event, index, issue = expected_action_result(request.scenario, expected, request.events)
        if event is None:
            detected_errors.append(f"Пропущено действие: {expected.action}")
            feedback.append(expected.rationale)
            competency_points[expected.competency].append(0)
            procedure_points.append(0)
            continue
        if issue:
            detected_errors.append(f"Неэффективное действие: {expected.action} — {issue}")
            feedback.append(expected.rationale)
            competency_points[expected.competency].append(0)
            procedure_points.append(0)
            value_points.append(0)
            previous_index = max(previous_index, index)
            continue
        time_score = max(0.0, 100 * (1 - event.at_s / expected.max_delay_s))
        order_score = 100.0 if index >= previous_index else 45.0
        if index < previous_index:
            detected_errors.append(f"Нарушена последовательность: {expected.action}")
        previous_index = max(previous_index, index)
        step_score = 0.55 * time_score + 0.45 * order_score
        competency_points[expected.competency].append(step_score)
        procedure_points.append(step_score)
        if expected.direction or expected.min_value is not None or expected.max_value is not None:
            value_points.append(100)

    forbidden = sorted(_expanded_actions(request).intersection(request.scenario.forbidden_actions))
    for action in forbidden:
        detected_errors.append(f"Критически неверное действие: {action}")

    outcome_errors, outcome_score = _outcome_result(request)
    detected_errors.extend(outcome_errors)
    if request.scenario.success_conditions:
        competency_points["effectiveness"].append(outcome_score)
    if value_points:
        competency_points["efficiency"].append(sum(value_points) / len(value_points))
    metrics = performance_metrics(
        request.scenario,
        request.events,
        request.telemetry,
        request.final_state,
    )
    competency_points["economic_operation"].append(
        max(0.0, 100 - metrics.fuel_overuse_pct * 2 - metrics.product_loss_t * 10)
    )
    competency_points["predictive_safety"].append(max(0.0, 100 - metrics.safety_risk_points))
    if metrics.unnecessary_actions:
        detected_errors.append(
            f"Лишние действия: {metrics.unnecessary_actions}; они не предусмотрены сценарием"
        )
    if metrics.fuel_overuse_pct > 3:
        detected_errors.append(
            f"Неоптимальный расход топлива: выше учебного эталона на {metrics.fuel_overuse_pct:g}%"
        )
    if metrics.product_loss_t > 0.01:
        detected_errors.append(f"Расчётные потери продукта: {metrics.product_loss_t:g} т")
    competencies = [
        CompetencyScore(competency=name, score=round(sum(values) / len(values), 1))
        for name, values in sorted(competency_points.items())
    ]
    procedure_score = sum(procedure_points) / len(procedure_points) if procedure_points else 0
    alarm_penalty = min(20, 4 * len(request.final_state.alarms))
    forbidden_penalty = 20 * len(forbidden)
    unnecessary_penalty = min(12, 2 * metrics.unnecessary_actions)
    deviation_penalty = min(15, metrics.deviation_integral / 20)
    resource_penalty = min(8, metrics.fuel_overuse_pct / 5)
    if request.scenario.success_conditions:
        base_score = 0.45 * procedure_score + 0.55 * outcome_score
    else:
        base_score = procedure_score
    total = round(
        max(
            0.0,
            min(
                100.0,
                base_score
                - alarm_penalty
                - forbidden_penalty
                - unnecessary_penalty
                - deviation_penalty
                - resource_penalty,
            ),
        ),
        1,
    )
    if outcome_errors:
        total = min(total, 59.0)
    ready_threshold = 80 if request.scenario.kind == ScenarioKind.EMERGENCY else 75
    ineffective = any(error.startswith("Неэффективное действие") for error in detected_errors)
    ready = total >= ready_threshold and not forbidden and not outcome_errors and not ineffective

    if ready:
        feedback.append("Технологическая цель достигнута безопасно и эффективными действиями.")
    else:
        feedback.append(
            "Повторите сценарий: оцениваются направление воздействия, диапазон и результат."
        )

    recommendation = None
    if not ready:
        recommendation = request.scenario.id
    elif request.scenario.id != "EMR-10":
        recommendation = "EMR-01" if request.scenario.kind == ScenarioKind.NORMAL else "EMR-10"

    return AssessmentReport(
        total_score=total,
        ready=ready,
        detected_errors=detected_errors,
        feedback=feedback,
        competencies=competencies,
        performance_metrics=metrics,
        recommended_scenario_id=recommendation,
    )
