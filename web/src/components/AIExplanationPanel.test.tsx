import { fireEvent, render, screen } from "@testing-library/react";
import { vi } from "vitest";

import type { ApiClient } from "../api";
import { AIExplanationPanel } from "./AIExplanationPanel";

test("loads explanation and humanizes action identifiers", async () => {
  const api = {
    explainErrors: vi.fn().mockResolvedValue({
      request_id: "request-1",
      task_type: "explain_operator_error",
      provider: "deterministic_fallback",
      model_alias: "explanation-small",
      policy_version: "explain-operator-error@1",
      summary: "Пропущено действие: set_feed",
      consequences: ["Цель не подтверждена."],
      correct_sequence: ["set_feed: снизить подачу."],
      evidence: [{ source_id: "assessor:v1", fact: "set_feed не выполнено" }],
      confidence: 1,
    }),
  } as unknown as ApiClient;
  render(<AIExplanationPanel api={api} sessionId="session-1" />);

  fireEvent.click(screen.getByRole("button", { name: "Объяснить результат" }));

  expect(await screen.findAllByText(/Установить расход сырья/)).not.toHaveLength(0);
  expect(screen.getByText(/проверяемый резервный алгоритм/i)).toBeInTheDocument();
  expect(api.explainErrors).toHaveBeenCalledWith("session-1");
});
