import { render, screen } from "@testing-library/react";

import type { ApiClient } from "../api";
import type { Scenario, TrainingSession } from "../types";
import { SessionReport } from "./SessionReport";

test("report recognizes a corrected action and localizes competency names", () => {
  const scenario = {
    id: "EMR-01",
    title: "Коррекция режима",
    expected_actions: [{
      action: "set_demulsifier",
      max_delay_s: 30,
      competency: "process_control",
      rationale: "Вернуть дозирование в диапазон.",
      min_value: 80,
      max_value: 130,
    }],
    initial_overrides: {},
    success_conditions: {},
  } as Scenario;
  const session = {
    id: "session-1",
    scenario_id: scenario.id,
    trainee_id: "operator",
    mode: "training",
    completion_reason: "success",
    state: { elapsed_s: 20 },
    events: [
      { action: "set_demulsifier", value: 50, at_s: 5, actor_id: "operator", created_at: "1" },
      { action: "set_demulsifier", value: 100, at_s: 10, actor_id: "operator", created_at: "2" },
    ],
    assessment_report: {
      total_score: 90,
      ready: true,
      detected_errors: [],
      feedback: [],
      competencies: [
        { competency: "economic_operation", score: 80 },
        { competency: "predictive_safety", score: 85 },
      ],
      performance_metrics: {
        missed_actions: 0,
        incorrect_actions: 1,
        unnecessary_actions: 0,
        alarm_count: 0,
        deviation_integral: 0,
        product_loss_t: 0,
        extra_energy_kwh: 0,
        safety_risk_points: 0,
        fuel_overuse_pct: 0,
      },
    },
  } as unknown as TrainingSession;

  render(<SessionReport api={{} as ApiClient} session={session} scenario={scenario} />);

  expect(screen.getByText(/исправлено после неудачной попытки/)).toBeInTheDocument();
  expect(screen.getByText("Экономичное ведение")).toBeInTheDocument();
  expect(screen.getByText("Предупреждение рисков")).toBeInTheDocument();
  expect(screen.getAllByText("Нет данных", { selector: "strong" })).toHaveLength(2);
});
