import { render, screen } from "@testing-library/react";
import { vi } from "vitest";

import type { ApiClient } from "../api";
import type { ProcessState } from "../types";
import { AIAssistantPanel } from "./AIAssistantPanel";

test("does not present a failed forecast as a safe state", async () => {
  const api = {
    earlyWarning: vi.fn().mockRejectedValue(new Error("offline")),
  } as unknown as ApiClient;

  render(
    <AIAssistantPanel
      api={api}
      sessionId="session-1"
      running
      state={{} as ProcessState}
    />,
  );

  expect(await screen.findByText("Прогноз временно недоступен")).toBeInTheDocument();
  expect(screen.queryByText("Негативный тренд не обнаружен")).not.toBeInTheDocument();
});

test("completed session hides live forecast and optimization", () => {
  const earlyWarning = vi.fn();
  const api = { earlyWarning } as unknown as ApiClient;

  render(
    <AIAssistantPanel
      api={api}
      sessionId="session-1"
      running={false}
      state={{} as ProcessState}
    />,
  );

  expect(screen.getByRole("heading", { name: "Разобрать принятые решения" })).toBeInTheDocument();
  expect(screen.queryByText(/отклонение впереди/i)).not.toBeInTheDocument();
  expect(screen.queryByText("Экономичность режима")).not.toBeInTheDocument();
  expect(earlyWarning).not.toHaveBeenCalled();
});
