from __future__ import annotations

from collections import defaultdict
from math import exp

from oilcode.domain import (
    CompetencyProfileItem,
    EarlyWarningReport,
    ForecastItem,
    LearningProfile,
    OperatingRecommendation,
    PerformanceMetrics,
    ProcessState,
    Scenario,
    ScenarioRecommendation,
    TelemetryPoint,
    TrainingSession,
)

TELEMETRY_FIELDS = (
    "feed_flow_m3_h",
    "elou_out_water_pct",
    "elou_out_salt_mg_l",
    "interface_level_pct",
    "furnace_out_temp_c",
    "furnace_fuel_pct",
    "column_pressure_bar",
    "column_bottom_level_pct",
    "valuable_product_yield_pct",
    "product_quality_index",
    "fuel_energy_kwh",
    "steam_consumption_t",
    "electricity_kwh",
    "product_loss_t",
    "operating_cost_rub",
)

LIMITS: dict[str, tuple[float, str]] = {
    "elou_out_salt_mg_l": (5.0, "high"),
    "elou_out_water_pct": (0.15, "high"),
    "furnace_out_temp_c": (370.0, "high"),
    "column_pressure_bar": (4.5, "high"),
    "interface_level_pct": (80.0, "high"),
    "column_bottom_level_pct": (80.0, "high"),
}


def telemetry_point(state: ProcessState) -> TelemetryPoint:
    return TelemetryPoint(
        at_s=state.elapsed_s,
        values={field: float(getattr(state, field)) for field in TELEMETRY_FIELDS},
        alarms=list(state.alarms),
    )


def _normalized_deviation(point: TelemetryPoint) -> float:
    total = 0.0
    for field, (limit, direction) in LIMITS.items():
        value = point.values.get(field)
        if value is None:
            continue
        if direction == "high":
            total += max(0.0, (value - limit) / max(abs(limit), 0.01))
    level = point.values.get("interface_level_pct")
    if level is not None and level < 20:
        total += (20 - level) / 20
    return total


def performance_metrics(
    scenario: Scenario,
    events,
    telemetry: list[TelemetryPoint],
    final_state: ProcessState,
) -> PerformanceMetrics:
    expected = [item.action for item in scenario.expected_actions]
    expected_set = set(expected)
    missing = sum(1 for action in expected if not any(event.action == action for event in events))
    unnecessary = sum(1 for event in events if event.action not in expected_set)
    incorrect = 0
    for action in expected_set:
        attempts = sum(1 for event in events if event.action == action)
        if attempts > 1:
            unnecessary += attempts - 1
    forbidden = sum(1 for event in events if event.action in scenario.forbidden_actions)
    incorrect += forbidden

    trigger_s = min((item.at_s for item in scenario.disturbances), default=0.0)
    detected = next((event.at_s for event in events if event.at_s >= trigger_s), None)
    detection_time = max(0.0, detected - trigger_s) if detected is not None else None

    ordered = sorted(telemetry, key=lambda item: item.at_s)
    deviation_integral = 0.0
    first_deviation: float | None = None
    recovery: float | None = None
    alarm_names: set[str] = set()
    for index, current in enumerate(ordered):
        deviation = _normalized_deviation(current)
        if index + 1 < len(ordered):
            deviation_integral += deviation * max(0.0, ordered[index + 1].at_s - current.at_s)
        alarm_names.update(current.alarms)
        if deviation > 0 and first_deviation is None:
            first_deviation = current.at_s
        elif first_deviation is not None and recovery is None and deviation == 0:
            recovery = max(0.0, current.at_s - first_deviation)

    first = ordered[0].values if ordered else {}
    last = ordered[-1].values if ordered else {}
    actual_energy = max(
        0.0,
        last.get("fuel_energy_kwh", final_state.fuel_energy_kwh)
        - first.get("fuel_energy_kwh", 0.0),
    )
    duration_h = max(final_state.elapsed_s, 0.0) / 3600
    benchmark_energy = 3000 * duration_h
    extra_energy = max(0.0, actual_energy - benchmark_energy)
    fuel_overuse = 100 * extra_energy / benchmark_energy if benchmark_energy else 0.0
    safety_risk = min(
        100.0,
        18.0 * forbidden + 4.0 * len(alarm_names) + min(40.0, deviation_integral / 10),
    )
    return PerformanceMetrics(
        detection_time_s=round(detection_time, 1) if detection_time is not None else None,
        recovery_time_s=round(recovery, 1) if recovery is not None else None,
        missed_actions=missing,
        incorrect_actions=incorrect,
        unnecessary_actions=unnecessary,
        alarm_count=len(alarm_names),
        deviation_integral=round(deviation_integral, 2),
        product_loss_t=round(final_state.product_loss_t, 3),
        extra_energy_kwh=round(extra_energy, 2),
        safety_risk_points=round(safety_risk, 1),
        fuel_overuse_pct=round(fuel_overuse, 1),
    )


def build_learning_profile(
    trainee_id: str,
    sessions: list[TrainingSession],
    scenarios: tuple[Scenario, ...] | list[Scenario],
) -> LearningProfile:
    completed = [
        item
        for item in sessions
        if item.trainee_id == trainee_id and item.assessment_report is not None
    ]
    competency_history: dict[str, list[float]] = defaultdict(list)
    for session in sorted(completed, key=lambda item: item.created_at):
        assert session.assessment_report is not None
        for score in session.assessment_report.competencies:
            competency_history[score.competency].append(score.score)

    profile_items: list[CompetencyProfileItem] = []
    for competency, values in sorted(competency_history.items()):
        weights = list(range(1, len(values) + 1))
        score = sum(value * weight for value, weight in zip(values, weights, strict=True)) / sum(
            weights
        )
        if len(values) < 2:
            trend = "insufficient_data"
        elif values[-1] - values[0] >= 5:
            trend = "improving"
        elif values[-1] - values[0] <= -5:
            trend = "declining"
        else:
            trend = "stable"
        profile_items.append(
            CompetencyProfileItem(
                competency=competency,
                score=round(score, 1),
                attempts=len(values),
                trend=trend,
            )
        )
    weak = [item.competency for item in profile_items if item.score < 75]
    if not weak and profile_items:
        weak = [min(profile_items, key=lambda item: item.score).competency]

    recommendations: list[ScenarioRecommendation] = []
    recent_ids = [item.scenario_id for item in completed[-3:]]
    for scenario in scenarios:
        competencies = {item.competency for item in scenario.expected_actions}
        matched = sorted(competencies.intersection(weak))
        relevance = 25.0 * len(matched)
        emergency_bonus = 8.0 if scenario.kind.value == "emergency" else 0.0
        repeat_penalty = 12.0 if scenario.id in recent_ids else 0.0
        score = max(0.0, min(100.0, 35.0 + relevance + emergency_bonus - repeat_penalty))
        reasons = [f"Развивает компетенцию «{item}»" for item in matched]
        if not reasons:
            reasons = ["Поддерживает достигнутый уровень компетенций"]
        recommendations.append(
            ScenarioRecommendation(scenario_id=scenario.id, score=score, reasons=reasons)
        )
    recommendations.sort(key=lambda item: (-item.score, item.scenario_id))
    overall = (
        sum(item.assessment_report.total_score for item in completed if item.assessment_report)
        / len(completed)
        if completed
        else 0.0
    )
    return LearningProfile(
        trainee_id=trainee_id,
        sessions_completed=len(completed),
        overall_score=round(overall, 1),
        competencies=profile_items,
        weak_competencies=weak,
        recommendations=recommendations[:5],
    )


def optimize_operating_mode(state: ProcessState) -> OperatingRecommendation:
    best: tuple[float, OperatingRecommendation] | None = None
    for feed in range(700, 1201, 50):
        for fuel in range(45, 81, 5):
            for water in (4.0, 5.0, 6.0, 7.0, 8.0):
                separation = min(
                    0.98,
                    max(
                        0.05,
                        0.30
                        + 0.0035 * state.demulsifier_pct
                        + 0.025 * water
                        + 0.002 * state.desalter_voltage_pct
                        + 0.006 * (state.elou_in_temp_c - 100)
                        - 0.0007 * state.crude_salt_mg_l
                        - 0.05 * state.crude_water_pct,
                    ),
                )
                salt = max(1.0, state.crude_salt_mg_l * 0.28 * (1 - separation))
                water_out = max(0.03, state.crude_water_pct * 0.75 * (1 - separation))
                temperature = 255 + 1.5 * fuel - 0.015 * feed
                pressure = 1.7 + 0.001 * feed + 0.012 * max(temperature - 340, 0)
                safe = salt <= 5 and water_out <= 0.15 and temperature <= 370 and pressure <= 4.5
                yield_pct = max(
                    45.0,
                    min(
                        82.0,
                        50
                        + 0.55 * state.crude_light_fraction_pct
                        + 0.08 * (temperature - 330)
                        - 2.5 * state.crude_sulfur_pct,
                    ),
                )
                quality = max(
                    0.0, min(100.0, 100 - 5 * max(salt - 3, 0) - 60 * max(water_out - 0.1, 0))
                )
                cost_h = fuel * 180 + water * feed * 0.7 + state.demulsifier_pct * 25 + feed * 0.12
                product_value = feed * state.crude_density_kg_m3 / 1000 * yield_pct / 100 * 22000
                objective = product_value - cost_h if safe else -1e12
                recommendation = OperatingRecommendation(
                    feed_flow_m3_h=float(feed),
                    furnace_fuel_pct=float(fuel),
                    wash_water_pct=water,
                    demulsifier_pct=state.demulsifier_pct,
                    predicted_yield_pct=round(yield_pct, 2),
                    predicted_quality_index=round(quality, 2),
                    predicted_cost_rub_h=round(cost_h, 2),
                    safe=safe,
                    explanation=[
                        "Режим выбран перебором допустимых уставок упрощённой MiFi-модели.",
                        (
                            f"Расчётные соль {salt:.2f} мг/л и вода {water_out:.3f}% "
                            "находятся в допустимом диапазоне."
                        ),
                        (
                            "Перед использованием коэффициенты должны быть откалиброваны "
                            "по данным установки."
                        ),
                    ],
                )
                if best is None or objective > best[0]:
                    best = (objective, recommendation)
    assert best is not None
    return best[1]


def early_warning(
    session_id,
    telemetry: list[TelemetryPoint],
    current_state: ProcessState,
    horizon_s: float = 240.0,
) -> EarlyWarningReport:
    ordered = sorted(telemetry, key=lambda item: item.at_s)
    warnings: list[ForecastItem] = []
    for parameter, (limit, _) in LIMITS.items():
        current = float(getattr(current_state, parameter))
        samples = [item for item in ordered[-20:] if parameter in item.values]
        slope = 0.0
        if len(samples) >= 2:
            elapsed = samples[-1].at_s - samples[0].at_s
            if elapsed > 0:
                slope = (samples[-1].values[parameter] - samples[0].values[parameter]) / elapsed
        predicted = current + slope * horizon_s
        time_to_limit = (limit - current) / slope if slope > 0 and current < limit else None
        breached = current >= limit
        approaching = predicted >= limit
        if not breached and not approaching:
            continue
        if breached:
            probability = 1.0
            severity = "critical"
            time_to_limit = 0.0
        else:
            margin = max(0.0, predicted - limit) / max(abs(limit), 0.01)
            probability = min(0.99, 0.55 + 0.4 * (1 - exp(-5 * margin)))
            severity = "warning" if probability < 0.85 else "critical"
        warnings.append(
            ForecastItem(
                parameter=parameter,
                current_value=round(current, 4),
                predicted_value=round(predicted, 4),
                limit=limit,
                horizon_s=horizon_s,
                time_to_limit_s=round(max(0.0, time_to_limit), 1)
                if time_to_limit is not None
                else None,
                probability=round(probability, 2),
                severity=severity,
                evidence=[
                    f"Линейный тренд рассчитан по {len(samples)} последним точкам.",
                    f"Скорость изменения: {slope:.5g} единиц/с.",
                ],
            )
        )
    warnings.sort(key=lambda item: (-item.probability, item.time_to_limit_s or 0))
    return EarlyWarningReport(
        session_id=session_id,
        generated_at_s=current_state.elapsed_s,
        horizon_s=horizon_s,
        warnings=warnings,
    )
