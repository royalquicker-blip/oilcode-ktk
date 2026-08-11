from __future__ import annotations

from oilcode.analytics import build_learning_profile, telemetry_point
from oilcode.assessment import expected_action_result
from oilcode.clients import AssessorClient, SimClient
from oilcode.domain import (
    AssessmentReport,
    AssessmentRequest,
    CommandFeedback,
    CompletionReason,
    OperatorCommand,
    ProcessState,
    Scenario,
    SessionStatus,
    SimulationStepRequest,
    TrainingMode,
    TrainingSession,
)
from oilcode.scenarios import all_scenarios, initial_state, scenario_by_id
from oilcode.store import SessionStore


def conditions_satisfied(session: TrainingSession, scenario: Scenario) -> bool:
    for field, target in scenario.success_conditions.items():
        actual = getattr(session.state, field, None)
        if isinstance(target, bool):
            if actual is not target:
                return False
        elif not isinstance(actual, (int, float)) or float(actual) > float(target):
            return False
    return True


def command_variants(command: OperatorCommand, scenario: Scenario) -> set[str]:
    variants = {command.action}
    state_fields = {
        "set_feed": "feed_flow_m3_h",
        "set_furnace_fuel": "furnace_fuel_pct",
        "set_wash_water": "wash_water_pct",
        "set_demulsifier": "demulsifier_pct",
    }
    initial = initial_state(scenario)
    state_field = state_fields.get(command.action)
    baseline = getattr(initial, state_field, None) if state_field else None
    if isinstance(baseline, (int, float)) and isinstance(command.value, (int, float)):
        direction = "increase" if float(command.value) > baseline else "decrease"
        variants.add(f"{command.action}:{direction}")
    return variants


def automatic_completion_reason(
    session: TrainingSession, scenario: Scenario, commands: list[OperatorCommand]
) -> CompletionReason | None:
    if any(
        command_variants(command, scenario).intersection(scenario.forbidden_actions)
        for command in commands
    ):
        return CompletionReason.CRITICAL_ACTION

    all_actions_done = all(
        expected_action_result(scenario, expected, session.events)[2] is None
        for expected in scenario.expected_actions
    )
    trigger_ready = not scenario.disturbances or session.state.scenario_triggered
    if all_actions_done and trigger_ready and conditions_satisfied(session, scenario):
        return CompletionReason.SUCCESS

    deadline = max((expected.max_delay_s for expected in scenario.expected_actions), default=120)
    if session.state.elapsed_s >= deadline + 30:
        return CompletionReason.TIMEOUT
    return None


def command_feedback(
    session: TrainingSession,
    scenario: Scenario,
    command: OperatorCommand,
    previous_state: ProcessState,
    emitted_events: list[str],
) -> CommandFeedback:
    labels = {
        "feed_flow_m3_h": ("Расход сырья", "м³/ч"),
        "furnace_fuel_pct": ("Топливо печи", "%"),
        "wash_water_pct": ("Промывная вода", "%"),
        "demulsifier_pct": ("Деэмульгатор", "%"),
        "backup_pump_running": ("Резервный насос", ""),
        "feed_pump_running": ("Сырьевой насос", ""),
        "ventilation_running": ("Вентиляция", ""),
        "furnace_trip": ("Останов печи", ""),
        "emergency_shutdown": ("Аварийный останов", ""),
    }
    affected_fields = {
        "set_feed": {"feed_flow_m3_h"},
        "set_furnace_fuel": {"furnace_fuel_pct"},
        "set_wash_water": {"wash_water_pct"},
        "set_demulsifier": {"demulsifier_pct"},
        "start_backup_pump": {"backup_pump_running"},
        "stop_feed_pump": {"feed_pump_running"},
        "start_ventilation": {"ventilation_running"},
        "trip_furnace": {"furnace_trip", "furnace_fuel_pct"},
        "emergency_shutdown": {
            "emergency_shutdown",
            "furnace_trip",
            "furnace_fuel_pct",
            "feed_flow_m3_h",
        },
    }.get(command.action, set())
    effects: list[str] = []
    for field in affected_fields:
        label, unit = labels[field]
        before = getattr(previous_state, field)
        after = getattr(session.state, field)
        if before == after:
            continue
        if isinstance(after, bool):
            effects.append(f"{label}: {'включено' if after else 'отключено'}")
        else:
            effects.append(f"{label}: {before:g} → {after:g} {unit}".strip())

    accepted = f"unknown_command:{command.action}" not in emitted_events
    expected_actions = [item.action for item in scenario.expected_actions]
    expected = next(
        (item for item in scenario.expected_actions if item.action == command.action),
        None,
    )
    value_issue = (
        expected_action_result(scenario, expected, session.events)[2] if expected else None
    )
    if not accepted:
        message = "Команда отклонена моделью: действие не поддерживается."
    elif value_issue and value_issue != "действие пропущено":
        message = f"Команда выполнена, но не решает задачу: {value_issue}."
    elif command.action in expected_actions and session.mode == TrainingMode.TRAINING:
        step = expected_actions.index(command.action) + 1
        message = f"Шаг {step} принят и записан в журнал."
    elif effects:
        message = "Команда принята, установка изменила состояние."
    else:
        message = (
            "Команда принята и записана в журнал. "
            "Организационное действие не изменяет показания модели."
        )

    next_hint = None
    if session.mode == TrainingMode.TRAINING:
        next_expected = next(
            (
                item
                for item in scenario.expected_actions
                if expected_action_result(scenario, item, session.events)[2] is not None
            ),
            None,
        )
        if next_expected:
            next_hint = f"Следующий шаг: {next_expected.action}. {next_expected.rationale}"
        elif not conditions_satisfied(session, scenario):
            next_hint = "Все действия выполнены. Дождитесь достижения целевых параметров."

    return CommandFeedback(
        action=command.action,
        accepted=accepted,
        message=message,
        effects=effects,
        next_hint=next_hint,
        at_s=session.state.elapsed_s,
    )


class SessionRuntime:
    def __init__(
        self,
        store: SessionStore,
        sim_client: SimClient,
        assessor_client: AssessorClient,
        tick_interval_s: float,
    ) -> None:
        self.store = store
        self.sim_client = sim_client
        self.assessor_client = assessor_client
        self.tick_interval_s = tick_interval_s

    async def step(
        self, session: TrainingSession, commands: list[OperatorCommand] | None = None
    ) -> TrainingSession:
        scenario = session.scenario_snapshot or scenario_by_id(session.scenario_id)
        previous_state = session.state.model_copy(deep=True)
        response = await self.sim_client.step(
            SimulationStepRequest(
                scenario=scenario,
                state=session.state,
                dt_s=self.tick_interval_s,
                commands=commands or [],
            )
        )
        session.state = response.state
        session.telemetry.append(telemetry_point(session.state))
        session.telemetry = session.telemetry[-7200:]
        if commands:
            session.command_feedback = command_feedback(
                session,
                scenario,
                commands[-1],
                previous_state,
                response.emitted_events,
            )
        completion_reason = automatic_completion_reason(session, scenario, commands or [])
        if completion_reason:
            await self.finish(session, completion_reason)
            return session
        await self.store.save(session)
        await self.store.publish(session)
        return session

    async def finish(self, session: TrainingSession, reason: CompletionReason) -> AssessmentReport:
        session.status = SessionStatus.COMPLETED
        session.completion_reason = reason
        report = await self.assessor_client.assess(
            AssessmentRequest(
                scenario=session.scenario_snapshot or scenario_by_id(session.scenario_id),
                final_state=session.state,
                events=session.events,
                telemetry=session.telemetry,
            )
        )
        session.assessment_report = report
        previous_sessions = [item for item in await self.store.list() if item.id != session.id]
        profile = build_learning_profile(
            session.trainee_id,
            [*previous_sessions, session],
            all_scenarios(),
        )
        if profile.recommendations:
            report.recommended_scenario_id = profile.recommendations[0].scenario_id
        await self.store.save(session)
        await self.store.publish(session)
        return report
