import { useEffect, useRef, useState } from "react";

import type { ApiClient } from "../api";
import {
  actionLabel,
  actionRequirement,
  conditionLabel,
  sessionStatusLabel,
} from "../training";
import type { Scenario, TrainingSession, UserAccount } from "../types";
import { Button } from "./Button";
import { SessionReport } from "./SessionReport";

interface Props {
  api: ApiClient;
  scenarios: Scenario[];
  initialSessions: TrainingSession[];
  accounts: UserAccount[];
  readOnly?: boolean;
}

const feedstockProfiles = {
  light: { name: "Лёгкая малосернистая", density_kg_m3: 815, water_pct: 0.3, salt_mg_l: 60, sulfur_pct: 0.7, light_fraction_pct: 42 },
  base: { name: "Базовая смесь", density_kg_m3: 850, water_pct: 0.5, salt_mg_l: 100, sulfur_pct: 1.5, light_fraction_pct: 30 },
  heavy: { name: "Тяжёлая сернистая", density_kg_m3: 925, water_pct: 1.2, salt_mg_l: 240, sulfur_pct: 3.2, light_fraction_pct: 18 },
};

export function InstructorPanel({
  api,
  scenarios,
  initialSessions,
  accounts,
  readOnly = false,
}: Props) {
  const [sessions, setSessions] = useState(initialSessions);
  const [scenarioId, setScenarioId] = useState(scenarios[0]?.id ?? "");
  const trainees = accounts.filter(
    (account) =>
      account.active &&
      account.roles.some((role) => role === "operator" || role === "field_operator"),
  );
  const [trainee, setTrainee] = useState(trainees[0]?.username ?? "");
  const [feedstockKind, setFeedstockKind] = useState<"light" | "base" | "heavy">("base");
  const [reportSessionId, setReportSessionId] = useState("");
  const [confirmDeleteId, setConfirmDeleteId] = useState("");
  const [confirmClear, setConfirmClear] = useState(false);
  const [busyAction, setBusyAction] = useState("");
  const [operationError, setOperationError] = useState("");
  const [operationNotice, setOperationNotice] = useState("");
  const [refreshOk, setRefreshOk] = useState(true);
  const selectedScenario = scenarios.find((item) => item.id === scenarioId);
  const reportSession = sessions.find((item) => item.id === reportSessionId);
  const reportScenario = scenarios.find(
    (item) => item.id === reportSession?.scenario_id,
  );
  const reportRef = useRef<HTMLDivElement | null>(null);

  useEffect(() => {
    if (reportSessionId && typeof reportRef.current?.scrollIntoView === "function") {
      reportRef.current.scrollIntoView({ behavior: "smooth", block: "start" });
    }
  }, [reportSessionId]);

  useEffect(() => {
    let active = true;
    const refresh = async () => {
      try {
        const nextSessions = await api.sessions();
        if (active) {
          setSessions(nextSessions);
          setRefreshOk(true);
        }
      } catch {
        if (active) setRefreshOk(false);
      }
    };
    const timer = window.setInterval(() => void refresh(), 1000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [api]);

  async function execute(
    key: string,
    operation: () => Promise<void>,
    successMessage: string,
  ) {
    setBusyAction(key);
    setOperationError("");
    setOperationNotice("");
    try {
      await operation();
      setOperationNotice(successMessage);
    } catch (reason) {
      setOperationError(
        reason instanceof Error ? reason.message : "Операция не выполнена",
      );
    } finally {
      setBusyAction("");
    }
  }

  async function create() {
    await execute("create", async () => {
      const session = await api.createSession(
        scenarioId,
        trainee,
        "combat",
        feedstockProfiles[feedstockKind],
      );
      setSessions((current) => [session, ...current]);
    }, "Испытание назначено оператору.");
  }

  async function control(
    session: TrainingSession,
    status: TrainingSession["status"],
  ) {
    await execute(`${session.id}:${status}`, async () => {
      const update = await api.control(session.id, status);
      setSessions((current) =>
        current.map((item) => (item.id === update.id ? update : item)),
      );
    }, status === "running" ? "Испытание запущено." : "Испытание приостановлено.");
  }

  async function complete(session: TrainingSession) {
    await execute(`${session.id}:complete`, async () => {
      const assessmentReport = await api.complete(session.id);
      setSessions((current) =>
        current.map((item) =>
          item.id === session.id
            ? { ...item, status: "completed", assessment_report: assessmentReport }
            : item,
        ),
      );
      setReportSessionId(session.id);
    }, "Испытание завершено, отчёт сформирован.");
  }

  async function remove(sessionId: string) {
    await execute(`${sessionId}:delete`, async () => {
      await api.deleteSession(sessionId);
      setSessions((current) => current.filter((item) => item.id !== sessionId));
      if (reportSessionId === sessionId) setReportSessionId("");
      setConfirmDeleteId("");
    }, "Сессия удалена.");
  }

  async function clearCompleted() {
    await execute("clear", async () => {
      await api.deleteCompletedSessions();
      setSessions((current) => current.filter((item) => item.status !== "completed"));
      if (reportSession?.status === "completed") setReportSessionId("");
      setConfirmClear(false);
    }, `Удалено завершённых сессий: ${completedCount}.`);
  }

  const completedCount = sessions.filter(
    (session) => session.status === "completed",
  ).length;

  return (
    <div
      className={
        readOnly
          ? "instructor-layout instructor-layout--readonly"
          : "instructor-layout"
      }
    >
      {!readOnly && (
        <section className="create-session-card">
          <p className="eyebrow">Конструктор тренировки</p>
          <h2>Новое испытание</h2>
          <p className="form-intro">Выберите три вещи: ситуацию, сотрудника и тип сырья. После назначения оператор увидит испытание в своём рабочем месте.</p>
          <label>
            1. Учебная ситуация
            <select
              value={scenarioId}
              onChange={(event) => setScenarioId(event.target.value)}
            >
              {scenarios.map((scenario) => (
                <option key={scenario.id} value={scenario.id}>
                  {scenario.id} · {scenario.title}
                </option>
              ))}
            </select>
          </label>
          {selectedScenario && (
            <details className="scenario-plan">
              <summary>{selectedScenario.title}</summary>
              <p>{selectedScenario.description}</p>
              <span>Что должен сделать оператор</span>
              <ol>
                {selectedScenario.expected_actions.map((item) => (
                  <li key={item.action}>
                    <strong>{actionLabel(item.action)}</strong>
                    <small>
                      до {item.max_delay_s} с · {item.rationale}
                    </small>
                    {actionRequirement(item) && (
                      <small>Эффективное воздействие: {actionRequirement(item)}</small>
                    )}
                  </li>
                ))}
              </ol>
              {Object.keys(selectedScenario.success_conditions).length > 0 && (
                <div className="condition-list">
                  <strong>Критерии успешного завершения</strong>
                  {Object.entries(selectedScenario.success_conditions).map(
                    ([field, target]) => (
                      <span key={field}>{conditionLabel(field, target)}</span>
                    ),
                  )}
                </div>
              )}
            </details>
          )}
          <label>
            2. Кто проходит испытание
            <select
              value={trainee}
              onChange={(event) => setTrainee(event.target.value)}
            >
              {trainees.map((account) => (
                <option key={account.username} value={account.username}>
                  {account.full_name} · {account.username}
                </option>
              ))}
            </select>
          </label>
          <label>
            3. На каком сырье работать
            <select value={feedstockKind} onChange={(event) => setFeedstockKind(event.target.value as typeof feedstockKind)}>
              <option value="light">Лёгкая малосернистая нефть</option>
              <option value="base">Базовая смесь</option>
              <option value="heavy">Тяжёлая сернистая нефть</option>
            </select>
            <small>
              Плотность {feedstockProfiles[feedstockKind].density_kg_m3} кг/м³ · вода {feedstockProfiles[feedstockKind].water_pct}% · соли {feedstockProfiles[feedstockKind].salt_mg_l} мг/л
            </small>
          </label>
          <p className="mode-explanation">
            Контрольное испытание проходит без подсказок. Оператор запускает
            тренировочный режим самостоятельно в своём рабочем месте.
          </p>
          <Button
            variant="primary"
            disabled={!trainee || Boolean(busyAction)}
            onClick={() => void create()}
          >
            Назначить испытание
          </Button>
        </section>
      )}

      <section className="session-table-card">
        <header>
          <div>
            <p className="eyebrow">Мониторинг</p>
            <h2>Учебные сессии</h2>
          </div>
          <div className="session-header-actions">
            <span className={refreshOk ? "data-fresh" : "data-stale"}>
              {refreshOk ? `${sessions.length} всего` : "Данные не обновляются"}
            </span>
            {!readOnly && completedCount > 0 && !confirmClear && (
              <Button variant="ghost" size="small" onClick={() => setConfirmClear(true)}>
                Очистить завершённые
              </Button>
            )}
            {!readOnly && confirmClear && (
              <>
                <Button
                  variant="danger"
                  size="small"
                  onClick={() => void clearCompleted()}
                >
                  Удалить {completedCount}?
                </Button>
                <Button variant="ghost" size="small" onClick={() => setConfirmClear(false)}>
                  Отмена
                </Button>
              </>
            )}
          </div>
        </header>
        {operationError && <p className="form-error session-operation-message" role="alert">{operationError}</p>}
        {operationNotice && <p className="form-success session-operation-message" aria-live="polite">{operationNotice}</p>}
        <div className="session-table">
          {sessions.map((session) => {
            const sessionScenario = scenarios.find(
              (item) => item.id === session.scenario_id,
            );
            const traineeAccount = accounts.find(
              (item) => item.username === session.trainee_id,
            );
            return (
            <article key={session.id}>
              <div>
                <strong>{sessionScenario?.title ?? session.scenario_id}</strong>
                <span>
                  {session.scenario_id} · {traineeAccount?.full_name ?? session.trainee_id} ·{" "}
                  {new Date(session.created_at).toLocaleDateString("ru-RU")} ·{" "}
                  {session.mode === "combat" ? "контрольное испытание" : "тренировка с подсказками"}
                </span>
              </div>
              <div>
                <small>Время</small>
                <strong>{session.state.elapsed_s.toFixed(1)} с</strong>
              </div>
              <div>
                <small>Действия / алармы</small>
                <strong>
                  {session.events.length} / {session.state.alarms.length}
                </strong>
              </div>
              <div className={`status-pill status-pill--${session.status}`}>
                {sessionStatusLabel(session.status)}
              </div>
              <div className="row-actions">
                {!readOnly &&
                  session.status !== "running" &&
                  session.status !== "completed" && (
                    <Button size="small" disabled={Boolean(busyAction)} onClick={() => void control(session, "running")}>
                      Пуск
                    </Button>
                  )}
                {!readOnly && session.status === "running" && (
                  <Button variant="ghost" size="small" disabled={Boolean(busyAction)} onClick={() => void control(session, "paused")}>
                    Пауза
                  </Button>
                )}
                {!readOnly && session.status !== "completed" && (
                  <Button variant="ghost" size="small" disabled={Boolean(busyAction)} onClick={() => void complete(session)}>
                    Завершить
                  </Button>
                )}
                {!readOnly &&
                  session.status === "completed" &&
                  !session.assessment_report && (
                    <Button size="small" disabled={Boolean(busyAction)} onClick={() => void complete(session)}>
                      Сформировать отчёт
                    </Button>
                  )}
                {session.assessment_report && (
                  <Button size="small" onClick={() => setReportSessionId(session.id)}>
                    Отчёт
                  </Button>
                )}
                {!readOnly && confirmDeleteId !== session.id && (
                  <Button
                    variant="ghost"
                    size="small"
                    className="delete-button"
                    onClick={() => setConfirmDeleteId(session.id)}
                  >
                    Удалить
                  </Button>
                )}
                {!readOnly && confirmDeleteId === session.id && (
                  <>
                    <Button
                      variant="danger"
                      size="small"
                      disabled={Boolean(busyAction)}
                      onClick={() => void remove(session.id)}
                    >
                      Подтвердить
                    </Button>
                    <Button variant="ghost" size="small" onClick={() => setConfirmDeleteId("")}>
                      Отмена
                    </Button>
                  </>
                )}
              </div>
            </article>
            );
          })}
          {!sessions.length && (
            <div className="empty-state">
              <p>Создайте первую учебную сессию.</p>
            </div>
          )}
        </div>
      </section>

      {reportSession?.assessment_report && (
        <div ref={reportRef}>
          <SessionReport api={api} session={reportSession} scenario={reportScenario} />
        </div>
      )}
    </div>
  );
}
