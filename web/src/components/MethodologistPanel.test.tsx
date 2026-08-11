import { fireEvent, render, screen } from "@testing-library/react";
import { vi } from "vitest";

import type { ApiClient } from "../api";
import type { TrainingSession, UserAccount } from "../types";
import { MethodologistPanel } from "./MethodologistPanel";

test("methodologist sees personal report history without assignment controls", () => {
  const accounts: UserAccount[] = [
    {
      username: "operator",
      full_name: "Иванов Иван Иванович",
      roles: ["operator"],
      active: true,
      identity_provider: "local",
      created_at: "2026-08-10T12:00:00Z",
      must_change_password: false,
    },
  ];
  const session = {
    id: "session-1",
    scenario_id: "EMR-01",
    trainee_id: "operator",
    created_at: "2026-08-10T12:00:00Z",
    assessment_report: { total_score: 86, ready: true },
  } as unknown as TrainingSession;
  const api = {
    sessions: vi.fn().mockResolvedValue([session]),
  } as unknown as ApiClient;

  render(
    <MethodologistPanel
      api={api}
      accounts={accounts}
      scenarios={[]}
      initialSessions={[session]}
    />,
  );

  expect(
    screen.getByRole("heading", { name: "Отчёты по обучаемым" }),
  ).toBeInTheDocument();
  expect(
    screen.getByRole("option", { name: /Иванов Иван Иванович/ }),
  ).toBeInTheDocument();
  expect(screen.getAllByText("86")).toHaveLength(2);
  expect(screen.getAllByText("Зачтено")).toHaveLength(2);
  expect(screen.queryByText(/назначить/i)).not.toBeInTheDocument();
});

test("methodologist gets guided knowledge and scenario forms without internal fields", () => {
  const accounts: UserAccount[] = [
    {
      username: "operator",
      full_name: "Иванов Иван Иванович",
      roles: ["operator"],
      active: true,
      identity_provider: "local",
      created_at: "2026-08-10T12:00:00Z",
      must_change_password: false,
    },
  ];
  const api = {
    sessions: vi.fn().mockResolvedValue([]),
  } as unknown as ApiClient;

  render(
    <MethodologistPanel
      api={api}
      accounts={accounts}
      scenarios={[]}
      initialSessions={[]}
      currentUsername="methodologist"
    />,
  );

  fireEvent.click(screen.getByRole("button", { name: /Добавить знания/ }));
  expect(screen.getByRole("heading", { name: "Научите виртуального инструктора" })).toBeInTheDocument();
  expect(screen.getByLabelText(/Что это за документ/)).toBeInTheDocument();
  expect(screen.getByLabelText(/Проверенный текст/)).toBeInTheDocument();
  expect(screen.queryByText(/source_id/i)).not.toBeInTheDocument();
  expect(screen.queryByText(/RAG/i)).not.toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: /Создать тренировку/ }));
  expect(screen.getByRole("heading", { name: "Опишите ситуацию обычными словами" })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Начальный/ })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Продвинутый/ })).toBeInTheDocument();
  expect(screen.getByRole("button", { name: /Экспертный/ })).toBeInTheDocument();
  expect(screen.queryByText(/fault_count/i)).not.toBeInTheDocument();
});

test("auditor only sees read-only reports", () => {
  const accounts: UserAccount[] = [
    {
      username: "operator",
      full_name: "Иванов Иван Иванович",
      roles: ["operator"],
      active: true,
      identity_provider: "local",
      created_at: "2026-08-10T12:00:00Z",
      must_change_password: false,
    },
  ];
  const knowledgeDocuments = vi.fn();
  const scenarioDrafts = vi.fn();
  const api = {
    sessions: vi.fn().mockResolvedValue([]),
    knowledgeDocuments,
    scenarioDrafts,
  } as unknown as ApiClient;

  render(
    <MethodologistPanel
      api={api}
      accounts={accounts}
      scenarios={[]}
      initialSessions={[]}
      currentUsername="auditor"
      readOnly
    />,
  );

  expect(screen.getByRole("heading", { name: "Результаты и журнал обучения" })).toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Добавить знания/ })).not.toBeInTheDocument();
  expect(screen.queryByRole("button", { name: /Создать тренировку/ })).not.toBeInTheDocument();
  expect(knowledgeDocuments).not.toHaveBeenCalled();
  expect(scenarioDrafts).not.toHaveBeenCalled();
});
