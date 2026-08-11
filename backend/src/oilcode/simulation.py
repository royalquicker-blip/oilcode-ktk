from __future__ import annotations

from math import exp

from oilcode.domain import (
    OperatorCommand,
    ProcessState,
    Scenario,
    SimulationStepRequest,
    SimulationStepResponse,
)

SUPPORTED_ACTIONS = frozenset(
    {
        "set_wash_water",
        "set_demulsifier",
        "set_feed",
        "set_furnace_fuel",
        "set_cooling",
        "set_steam",
        "start_backup_pump",
        "stop_feed_pump",
        "start_ventilation",
        "trip_furnace",
        "emergency_shutdown",
        "acknowledge_alarm",
        "notify_instructor",
        "request_field_check",
        "request_laboratory_sample",
        "verify_instrument",
        "apply_loto",
        "perform_gas_test",
        "close_work_permit",
    }
)

SUPPORTED_DISTURBANCES = frozenset(
    {
        "feed_water_increase",
        "feed_salt_increase",
        "feed_density_change",
        "feed_light_fraction_change",
        "demulsifier_loss",
        "feed_loss",
        "steam_loss",
        "power_loss",
        "cooling_loss",
        "instrument_air_loss",
        "furnace_coil_overheat",
        "pump_seal_leak",
        "ventilation_failure",
        "column_water_breakthrough",
        "desalter_voltage_loss",
        "interface_level_high",
        "furnace_flame_loss",
        "vacuum_loss",
        "esd_false_trip",
    }
)


def _approach(current: float, target: float, dt_s: float, tau_s: float) -> float:
    return target + (current - target) * exp(-dt_s / tau_s)


def _clamp(value: float, low: float, high: float) -> float:
    return max(low, min(high, value))


def _apply_command(state: ProcessState, command: OperatorCommand, events: list[str]) -> None:
    value = command.value
    actions = {
        "set_wash_water": ("wash_water_pct", 0.0, 12.0),
        "set_demulsifier": ("demulsifier_pct", 0.0, 160.0),
        "set_feed": ("feed_flow_m3_h", 0.0, 1300.0),
        "set_furnace_fuel": ("furnace_fuel_pct", 0.0, 100.0),
        "set_cooling": ("cooling_pct", 0.0, 130.0),
        "set_steam": ("steam_pct", 0.0, 130.0),
    }
    if command.action in actions and isinstance(value, (int, float)):
        field, low, high = actions[command.action]
        setattr(state, field, _clamp(float(value), low, high))
    elif command.action == "start_backup_pump":
        state.backup_pump_running = True
    elif command.action == "stop_feed_pump":
        state.feed_pump_running = False
    elif command.action == "start_ventilation":
        state.ventilation_running = True
    elif command.action == "trip_furnace":
        state.furnace_trip = True
        state.furnace_fuel_pct = 0
    elif command.action == "emergency_shutdown":
        state.emergency_shutdown = True
        state.furnace_trip = True
        state.furnace_fuel_pct = 0
        state.feed_flow_m3_h = 0
    elif command.action in {
        "acknowledge_alarm",
        "notify_instructor",
        "request_field_check",
        "request_laboratory_sample",
        "verify_instrument",
        "apply_loto",
        "perform_gas_test",
        "close_work_permit",
    }:
        pass
    else:
        events.append(f"unknown_command:{command.action}")
        return
    events.append(f"command_applied:{command.action}")


def _apply_disturbances(state: ProcessState, scenario: Scenario, previous_elapsed: float) -> None:
    for disturbance in scenario.disturbances:
        if not (previous_elapsed < disturbance.at_s <= state.elapsed_s):
            continue
        state.scenario_triggered = True
        magnitude = disturbance.magnitude
        match disturbance.type:
            case "feed_water_increase":
                state.crude_water_pct += float(magnitude or 0.5)
            case "feed_salt_increase":
                state.crude_salt_mg_l += float(magnitude or 100)
            case "feed_density_change":
                state.crude_density_kg_m3 = float(magnitude or 900)
            case "feed_light_fraction_change":
                state.crude_light_fraction_pct = float(magnitude or 20)
            case "demulsifier_loss":
                state.demulsifier_pct = float(magnitude or 20)
            case "feed_loss":
                state.feed_pump_running = False
            case "steam_loss":
                state.steam_pct = float(magnitude or 0)
            case "power_loss":
                state.electrical_power = False
                state.feed_pump_running = False
            case "cooling_loss":
                state.cooling_pct = float(magnitude or 10)
            case "instrument_air_loss":
                state.instrument_air_pct = float(magnitude or 0)
            case "furnace_coil_overheat":
                state.furnace_out_temp_c += float(magnitude or 35)
            case "pump_seal_leak":
                state.alarms.append("LEL_HIGH")
            case "ventilation_failure":
                state.ventilation_running = False
            case "column_water_breakthrough":
                state.column_pressure_bar += float(magnitude or 1.2)
            case "desalter_voltage_loss":
                state.desalter_voltage_pct = float(magnitude or 20)
            case "interface_level_high":
                state.interface_level_pct = float(magnitude or 85)
            case "furnace_flame_loss":
                state.furnace_trip = True
            case "vacuum_loss":
                state.column_pressure_bar += float(magnitude or 0.8)
            case "esd_false_trip":
                state.emergency_shutdown = True


def simulate_step(request: SimulationStepRequest) -> SimulationStepResponse:
    state = request.state.model_copy(deep=True)
    emitted: list[str] = []
    previous_elapsed = state.elapsed_s
    state.elapsed_s = round(state.elapsed_s + request.dt_s, 3)

    for command in request.commands:
        _apply_command(state, command, emitted)
    _apply_disturbances(state, request.scenario, previous_elapsed)

    pump_factor = 1.0 if state.feed_pump_running or state.backup_pump_running else 0.0
    power_factor = 1.0 if state.electrical_power and not state.emergency_shutdown else 0.0
    target_feed = state.feed_flow_m3_h * pump_factor * power_factor
    state.feed_flow_m3_h = _approach(state.feed_flow_m3_h, target_feed, request.dt_s, 8)

    separation_efficiency = _clamp(
        0.30
        + 0.0035 * state.demulsifier_pct
        + 0.025 * state.wash_water_pct
        + 0.002 * state.desalter_voltage_pct
        + 0.006 * (state.elou_in_temp_c - 100)
        - 0.008 * abs(state.interface_level_pct - 50)
        - 0.0007 * state.crude_salt_mg_l
        - 0.05 * state.crude_water_pct,
        0.05,
        0.98,
    )
    water_target = _clamp(state.crude_water_pct * 0.75 * (1 - separation_efficiency), 0.03, 2.0)
    salt_target = _clamp(state.crude_salt_mg_l * 0.28 * (1 - separation_efficiency), 1.0, 150.0)
    state.elou_out_water_pct = _approach(state.elou_out_water_pct, water_target, request.dt_s, 25)
    state.elou_out_salt_mg_l = _approach(state.elou_out_salt_mg_l, salt_target, request.dt_s, 35)

    furnace_target = (
        40.0
        if state.furnace_trip or state.emergency_shutdown
        else 255 + 1.5 * state.furnace_fuel_pct - 0.015 * state.feed_flow_m3_h
    )
    state.furnace_out_temp_c = _approach(state.furnace_out_temp_c, furnace_target, request.dt_s, 18)
    pressure_target = _clamp(
        1.7
        + 0.001 * state.feed_flow_m3_h
        + 0.012 * max(state.furnace_out_temp_c - 340, 0)
        + 0.006 * (100 - state.cooling_pct)
        + 0.002 * (100 - state.steam_pct),
        0.5,
        8.0,
    )
    state.column_pressure_bar = _approach(
        state.column_pressure_bar, pressure_target, request.dt_s, 14
    )

    yield_target = _clamp(
        50
        + 0.55 * state.crude_light_fraction_pct
        + 0.08 * (state.furnace_out_temp_c - 330)
        - 2.5 * state.crude_sulfur_pct,
        45,
        82,
    )
    quality_target = _clamp(
        100
        - 5 * max(state.elou_out_salt_mg_l - 3, 0)
        - 60 * max(state.elou_out_water_pct - 0.1, 0),
        0,
        100,
    )
    state.valuable_product_yield_pct = _approach(
        state.valuable_product_yield_pct, yield_target, request.dt_s, 45
    )
    state.product_quality_index = _approach(
        state.product_quality_index, quality_target, request.dt_s, 30
    )

    dt_h = request.dt_s / 3600
    fuel_kw = 50 * state.furnace_fuel_pct
    steam_t_h = 0.12 * state.steam_pct
    electricity_kw = 450 if state.electrical_power else 0
    offspec = max(0.0, 1 - state.product_quality_index / 100)
    throughput_t_h = state.feed_flow_m3_h * state.crude_density_kg_m3 / 1000
    state.fuel_energy_kwh += fuel_kw * dt_h
    state.steam_consumption_t += steam_t_h * dt_h
    state.electricity_kwh += electricity_kw * dt_h
    state.product_loss_t += throughput_t_h * offspec * dt_h
    state.operating_cost_rub += (fuel_kw * 4.2 + steam_t_h * 1800 + electricity_kw * 6.5) * dt_h

    alarms = set(state.alarms)
    checks = {
        "SALT_HIGH": state.elou_out_salt_mg_l > 5,
        "WATER_HIGH": state.elou_out_water_pct > 0.15,
        "INTERFACE_LEVEL_HIGH": state.interface_level_pct > 80,
        "FEED_LOW": state.feed_flow_m3_h < 400,
        "FURNACE_TEMP_HIGH": state.furnace_out_temp_c > 370,
        "COLUMN_PRESSURE_HIGH": state.column_pressure_bar > 4.5,
        "POWER_LOSS": not state.electrical_power,
        "VENTILATION_FAILURE": not state.ventilation_running,
        "ESD_ACTIVE": state.emergency_shutdown,
    }
    for alarm, active in checks.items():
        if active:
            alarms.add(alarm)
        else:
            alarms.discard(alarm)
    state.alarms = sorted(alarms)

    for field in (
        "wash_water_pct",
        "demulsifier_pct",
        "interface_level_pct",
        "desalter_voltage_pct",
        "furnace_fuel_pct",
        "cooling_pct",
        "steam_pct",
        "instrument_air_pct",
    ):
        setattr(state, field, _clamp(getattr(state, field), 0, 160))
    state.feed_flow_m3_h = _clamp(state.feed_flow_m3_h, 0, 1300)
    state.column_pressure_bar = _clamp(state.column_pressure_bar, 0.1, 10)
    state.furnace_out_temp_c = _clamp(state.furnace_out_temp_c, 20, 500)
    state.crude_density_kg_m3 = _clamp(state.crude_density_kg_m3, 700, 1050)
    state.crude_water_pct = _clamp(state.crude_water_pct, 0, 10)
    state.crude_salt_mg_l = _clamp(state.crude_salt_mg_l, 0, 5000)
    state.crude_sulfur_pct = _clamp(state.crude_sulfur_pct, 0, 8)
    state.crude_light_fraction_pct = _clamp(state.crude_light_fraction_pct, 5, 70)

    return SimulationStepResponse(state=state, emitted_events=emitted)
