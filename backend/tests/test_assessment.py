from oilcode.assessment import assess
from oilcode.domain import AssessmentRequest, Role, SessionEvent
from oilcode.scenarios import initial_state, scenario_by_id


def test_perfect_sequence_is_ready_and_explained() -> None:
    scenario = scenario_by_id("EMR-01")
    events = [
        SessionEvent(
            at_s=index * 5,
            action=item.action,
            value={"set_demulsifier": 100, "set_wash_water": 6}.get(item.action),
            actor_id="trainee",
            actor_role=Role.OPERATOR,
        )
        for index, item in enumerate(scenario.expected_actions, start=1)
    ]
    report = assess(
        AssessmentRequest(scenario=scenario, final_state=initial_state(scenario), events=events)
    )
    assert report.ready
    assert report.total_score >= 80
    assert report.feedback
    assert report.competencies


def test_missing_actions_produce_adaptive_recommendation() -> None:
    scenario = scenario_by_id("EMR-07")
    report = assess(
        AssessmentRequest(scenario=scenario, final_state=initial_state(scenario), events=[])
    )
    assert not report.ready
    assert report.recommended_scenario_id == scenario.id
    assert len(report.detected_errors) >= len(scenario.expected_actions)
    assert any("целевое состояние" in error for error in report.detected_errors)


def test_forbidden_direction_is_detected_from_command_value() -> None:
    scenario = scenario_by_id("EMR-02")
    events = [
        SessionEvent(
            at_s=10,
            action="set_furnace_fuel",
            value=85,
            actor_id="trainee",
            actor_role=Role.OPERATOR,
        )
    ]
    report = assess(
        AssessmentRequest(
            scenario=scenario,
            final_state=initial_state(scenario),
            events=events,
        )
    )
    assert "Критически неверное действие: set_furnace_fuel:increase" in report.detected_errors
    assert not report.ready


def test_forbidden_sequence_is_detected() -> None:
    scenario = scenario_by_id("EMR-08")
    events = [
        SessionEvent(
            at_s=10,
            action="start_backup_pump",
            actor_id="trainee",
            actor_role=Role.OPERATOR,
        ),
        SessionEvent(
            at_s=20,
            action="stop_feed_pump",
            actor_id="trainee",
            actor_role=Role.OPERATOR,
        ),
    ]
    report = assess(
        AssessmentRequest(
            scenario=scenario,
            final_state=initial_state(scenario),
            events=events,
        )
    )
    assert "Критически неверное действие: start_backup_pump:before_stop" in report.detected_errors


def test_wrong_setpoint_is_not_rewarded_as_correct_action() -> None:
    scenario = scenario_by_id("NRM-02")
    final_state = initial_state(scenario).model_copy(update={"furnace_trip": True})
    values = {"set_feed": 1200, "set_furnace_fuel": 80}
    events = [
        SessionEvent(
            at_s=index * 5,
            action=item.action,
            value=values.get(item.action),
            actor_id="trainee",
            actor_role=Role.OPERATOR,
        )
        for index, item in enumerate(scenario.expected_actions, start=1)
    ]
    report = assess(AssessmentRequest(scenario=scenario, final_state=final_state, events=events))
    assert not report.ready
    assert any(
        error.startswith("Неэффективное действие: set_feed") for error in report.detected_errors
    )
    assert any(item.competency == "efficiency" and item.score == 0 for item in report.competencies)


def test_failed_process_outcome_caps_score_below_passing() -> None:
    scenario = scenario_by_id("EMR-05")
    final_state = initial_state(scenario).model_copy(update={"column_pressure_bar": 6.0})
    values = {"set_feed": 600, "set_furnace_fuel": 30}
    events = [
        SessionEvent(
            at_s=index * 3,
            action=item.action,
            value=values.get(item.action),
            actor_id="trainee",
            actor_role=Role.OPERATOR,
        )
        for index, item in enumerate(scenario.expected_actions, start=1)
    ]
    report = assess(AssessmentRequest(scenario=scenario, final_state=final_state, events=events))
    assert report.total_score <= 59
    assert not report.ready
    assert any("Не достигнуто целевое состояние" in error for error in report.detected_errors)
