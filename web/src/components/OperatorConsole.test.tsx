import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { vi } from "vitest";

import type { ApiClient } from "../api";
import type { ProcessState, Scenario, TrainingSession } from "../types";
import { OperatorConsole } from "./OperatorConsole";

const state: ProcessState = {
  elapsed_s: 10,
  feed_flow_m3_h: 1000,
  wash_water_pct: 5,
  demulsifier_pct: 100,
  elou_in_temp_c: 125,
  elou_out_water_pct: 0.1,
  elou_out_salt_mg_l: 4,
  interface_level_pct: 50,
  desalter_voltage_pct: 100,
  furnace_out_temp_c: 360,
  furnace_fuel_pct: 60,
  column_pressure_bar: 2,
  column_bottom_level_pct: 50,
  crude_density_kg_m3: 850,
  crude_water_pct: 0.5,
  crude_salt_mg_l: 100,
  crude_sulfur_pct: 1.5,
  crude_light_fraction_pct: 30,
  valuable_product_yield_pct: 65,
  product_quality_index: 90,
  fuel_energy_kwh: 0,
  steam_consumption_t: 0,
  electricity_kwh: 0,
  product_loss_t: 0,
  operating_cost_rub: 0,
  cooling_pct: 100,
  steam_pct: 100,
  feed_pump_running: true,
  backup_pump_running: false,
  ventilation_running: true,
  furnace_trip: false,
  emergency_shutdown: false,
  alarms: [],
};

test("setpoint change is sent only after explicit confirmation", async () => {
  const scenario = {
    id: "NRM-01",
    title: "Проверка расхода",
    kind: "normal",
    description: "Изменить расход.",
    initial_overrides: {},
    source_ref: "test",
    tags: [],
    expected_actions: [{
      action: "set_feed",
      max_delay_s: 30,
      competency: "process_control",
      rationale: "Стабилизировать режим.",
    }],
    forbidden_actions: [],
    success_conditions: {},
  } as Scenario;
  const session = {
    id: "session-1",
    scenario_id: scenario.id,
    trainee_id: "operator",
    instructor_id: "operator",
    mode: "training",
    status: "running",
    state,
    events: [],
    telemetry: [],
    created_at: "2026-08-10T12:00:00Z",
    updated_at: "2026-08-10T12:00:00Z",
  } as TrainingSession;
  const socket = { close: vi.fn(), send: vi.fn() };
  const command = vi.fn().mockResolvedValue(session);
  const api = {
    sessionSocket: vi.fn().mockResolvedValue(socket),
    command,
  } as unknown as ApiClient;

  render(<OperatorConsole api={api} scenarios={[scenario]} initialSessions={[session]} />);

  fireEvent.change(screen.getByLabelText("Расход сырья"), { target: { value: "900" } });
  expect(command).not.toHaveBeenCalled();

  const apply = screen.getAllByRole("button", { name: "Применить" }).find(
    (button) => !(button as HTMLButtonElement).disabled,
  );
  expect(apply).toBeDefined();
  fireEvent.click(apply!);

  await waitFor(() => expect(command).toHaveBeenCalledWith("session-1", "set_feed", 900));
});
