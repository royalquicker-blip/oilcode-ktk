from uuid import uuid4

from oilcode.analytics import (
    build_learning_profile,
    early_warning,
    optimize_operating_mode,
    performance_metrics,
    telemetry_point,
)
from oilcode.domain import (
    AssessmentReport,
    CompetencyScore,
    ProcessState,
    Role,
    SessionEvent,
    TelemetryPoint,
    TrainingSession,
)
from oilcode.scenarios import initial_state, load_scenarios, scenario_by_id


def test_performance_metrics_include_detection_recovery_resources_and_risk() -> None:
    scenario = scenario_by_id("EMR-05")
    events = [
        SessionEvent(
            at_s=25,
            action="acknowledge_alarm",
            actor_id="operator",
            actor_role=Role.OPERATOR,
        ),
        SessionEvent(
            at_s=30,
            action="unnecessary_switch",
            actor_id="operator",
            actor_role=Role.OPERATOR,
        ),
    ]
    telemetry = [
        TelemetryPoint(at_s=10, values={"column_pressure_bar": 5.0}),
        TelemetryPoint(at_s=20, values={"column_pressure_bar": 5.5}),
        TelemetryPoint(at_s=40, values={"column_pressure_bar": 3.0}),
    ]
    final = initial_state(scenario).model_copy(
        update={"elapsed_s": 40, "product_loss_t": 1.2, "fuel_energy_kwh": 80}
    )

    metrics = performance_metrics(scenario, events, telemetry, final)

    assert metrics.detection_time_s == 15
    assert metrics.recovery_time_s == 30
    assert metrics.unnecessary_actions == 1
    assert metrics.deviation_integral > 0
    assert metrics.product_loss_t == 1.2
    assert metrics.safety_risk_points > 0


def test_learning_profile_prioritizes_weak_competency() -> None:
    report = AssessmentReport(
        total_score=62,
        ready=False,
        detected_errors=["test"],
        feedback=["test"],
        competencies=[
            CompetencyScore(competency="safety", score=40),
            CompetencyScore(competency="quality", score=90),
        ],
    )
    session = TrainingSession(
        scenario_id="EMR-04",
        trainee_id="operator",
        instructor_id="instructor",
        assessment_report=report,
    )

    profile = build_learning_profile("operator", [session], load_scenarios())

    assert profile.sessions_completed == 1
    assert profile.weak_competencies == ["safety"]
    assert any("safety" in " ".join(item.reasons) for item in profile.recommendations)


def test_optimizer_returns_safe_calibratable_mode_for_variable_feedstock() -> None:
    state = ProcessState(
        crude_density_kg_m3=925,
        crude_water_pct=1.2,
        crude_salt_mg_l=240,
        crude_sulfur_pct=3.2,
        crude_light_fraction_pct=18,
    )

    recommendation = optimize_operating_mode(state)

    assert recommendation.safe
    assert 700 <= recommendation.feed_flow_m3_h <= 1200
    assert recommendation.predicted_cost_rub_h > 0
    assert any("откалиброваны" in item for item in recommendation.explanation)


def test_early_warning_predicts_limit_crossing_before_alarm() -> None:
    session_id = uuid4()
    telemetry = [
        TelemetryPoint(at_s=0, values={"column_pressure_bar": 3.0}),
        TelemetryPoint(at_s=10, values={"column_pressure_bar": 3.5}),
        TelemetryPoint(at_s=20, values={"column_pressure_bar": 4.0}),
    ]
    state = ProcessState(elapsed_s=20, column_pressure_bar=4.0)

    report = early_warning(session_id, telemetry, state, horizon_s=60)

    pressure = next(item for item in report.warnings if item.parameter == "column_pressure_bar")
    assert pressure.current_value < pressure.limit
    assert pressure.predicted_value > pressure.limit
    assert pressure.time_to_limit_s == 10


def test_telemetry_snapshot_contains_economic_kpis() -> None:
    point = telemetry_point(ProcessState(fuel_energy_kwh=12.5, product_loss_t=0.3))

    assert point.values["fuel_energy_kwh"] == 12.5
    assert point.values["product_loss_t"] == 0.3
