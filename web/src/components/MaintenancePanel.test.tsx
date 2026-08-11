import { render, screen } from "@testing-library/react";

import type { Scenario } from "../types";
import { MaintenancePanel } from "./MaintenancePanel";

test("maintenance worker sees relevant safety cards", () => {
  const scenario = {
    id: "NRM-05",
    title: "Подготовка теплообменника к ремонту",
    description: "Безопасно подготовить оборудование.",
    expected_actions: [
      {
        action: "apply_loto",
        max_delay_s: 60,
        competency: "safety",
        rationale: "Исключить ошибочную подачу энергии.",
      },
    ],
  } as Scenario;

  render(<MaintenancePanel scenarios={[scenario]} />);

  expect(screen.getByRole("heading", { name: "Карты безопасной подготовки работ" })).toBeInTheDocument();
  expect(screen.getByText("Подготовка теплообменника к ремонту")).toBeInTheDocument();
  expect(screen.getByText("Выполнить LOTO")).toBeInTheDocument();
  expect(screen.getByText("Только просмотр")).toBeInTheDocument();
});
