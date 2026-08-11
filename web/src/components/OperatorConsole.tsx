import { useEffect, useMemo, useState } from "react";

import type { ApiClient } from "../api";
import {
  actionLabel,
  actionLabels,
  alarmLabel,
  actionRequirement,
  actionValueIssue,
  conditionLabel,
  sessionStatusLabel,
} from "../training";
import type { Scenario, TrainingSession } from "../types";
import { AIExplanationPanel } from "./AIExplanationPanel";
import { AIAssistantPanel } from "./AIAssistantPanel";
import { Button } from "./Button";
import { MetricCard } from "./MetricCard";

interface Props {
  api: ApiClient;
  scenarios: Scenario[];
  initialSessions: TrainingSession[];
}

const setpointActions = new Set([
  "set_feed",
  "set_furnace_fuel",
  "set_wash_water",
  "set_demulsifier",
]);

interface SetpointControlProps {
  id: string;
  label: string;
  value: number;
  min: number;
  max: number;
  step: number;
  unit: string;
  decimals?: number;
  disabled: boolean;
  onCommit: (value: number) => void;
}

function SetpointControl({
  id,
  label,
  value,
  min,
  max,
  step,
  unit,
  decimals = 0,
  disabled,
  onCommit,
}: SetpointControlProps) {
  const [draft, setDraft] = useState<number | null>(null);
  const displayValue = draft ?? value;
  const changed = draft !== null && Math.abs(draft - value) > Number.EPSILON;

  return (
    <div className="setpoint">
      <label htmlFor={id}>{label}</label>
      <input
        id={id}
        type="range"
        min={min}
        max={max}
        step={step}
        value={displayValue}
        disabled={disabled}
        onChange={(event) => setDraft(Number(event.target.value))}
      />
      <strong>{displayValue.toFixed(decimals)}{unit}</strong>
      <Button
        size="small"
        variant={changed ? "primary" : "ghost"}
        disabled={disabled || !changed}
        onClick={() => {
          onCommit(displayValue);
          setDraft(null);
        }}
      >
        Применить
      </Button>
    </div>
  );
}

export function OperatorConsole({
  api,
  scenarios,
  initialSessions,
}: Props) {
  const [sessions, setSessions] = useState(initialSessions);
  const [selectedId, setSelectedId] = useState(initialSessions[0]?.id ?? "");
  const [newScenarioId, setNewScenarioId] = useState(scenarios[0]?.id ?? "");
  const [starting, setStarting] = useState(false);
  const [pendingAction, setPendingAction] = useState("");
  const [confirmAction, setConfirmAction] = useState("");
  const [commandError, setCommandError] = useState("");
  const [utilityPanel, setUtilityPanel] = useState<"task" | "ai" | null>(null);
  const [showArchiveDetails, setShowArchiveDetails] = useState(false);
  const [connectionState, setConnectionState] = useState<
    "connecting" | "connected" | "disconnected"
  >("connecting");
  const session = sessions.find((item) => item.id === selectedId);
  const scenario = scenarios.find(
    (item) => item.id === session?.scenario_id,
  );

  useEffect(() => {
    if (!selectedId) return;
    let active = true;
    let socket: WebSocket | undefined;
    let reconnectTimer: number | undefined;
    let attempts = 0;

    const connect = async () => {
      setConnectionState("connecting");
      try {
        const nextSocket = await api.sessionSocket(selectedId);
        if (!active) {
          nextSocket.close();
          return;
        }
        socket = nextSocket;
        socket.onopen = () => {
          attempts = 0;
          setConnectionState("connected");
          socket?.send("subscribe");
        };
        socket.onmessage = (event) => {
          try {
            const update = JSON.parse(event.data) as TrainingSession;
            setSessions((current) =>
              current.map((item) => (item.id === update.id ? update : item)),
            );
          } catch {
            setConnectionState("disconnected");
          }
        };
        socket.onerror = () => setConnectionState("disconnected");
        socket.onclose = () => {
          if (!active) return;
          setConnectionState("disconnected");
          attempts += 1;
          reconnectTimer = window.setTimeout(
            () => void connect(),
            Math.min(1000 * 2 ** attempts, 10_000),
          );
        };
      } catch {
        if (!active) return;
        setConnectionState("disconnected");
        attempts += 1;
        reconnectTimer = window.setTimeout(
          () => void connect(),
          Math.min(1000 * 2 ** attempts, 10_000),
        );
      }
    };

    setShowArchiveDetails(false);
    void connect();
    return () => {
      active = false;
      if (reconnectTimer) window.clearTimeout(reconnectTimer);
      socket?.close();
    };
  }, [api, selectedId]);

  const trend = useMemo(() => {
    if (!session) return "0,40 110,40";
    const samples = session.telemetry
      .slice(-40)
      .map((point) => point.values.elou_out_salt_mg_l)
      .filter((value): value is number => Number.isFinite(value));
    if (!samples.length) samples.push(session.state.elou_out_salt_mg_l);
    if (samples.length === 1) samples.push(samples[0]);
    return samples
      .map((value, index) => {
        const x = (index / (samples.length - 1)) * 110;
        const y = 40 - Math.min(12, Math.max(0, value)) * 3;
        return `${x.toFixed(1)},${y.toFixed(1)}`;
      })
      .join(" ");
  }, [session]);

  async function command(action: string, value?: number) {
    if (!session) return;
    setPendingAction(action);
    setCommandError("");
    try {
      const update = await api.command(session.id, action, value);
      setSessions((current) =>
        current.map((item) => (item.id === update.id ? update : item)),
      );
    } catch (reason) {
      setCommandError(
        reason instanceof Error ? reason.message : "Команда не была выполнена",
      );
    } finally {
      setPendingAction("");
      setConfirmAction("");
    }
  }

  async function startTraining() {
    if (!newScenarioId) return;
    setStarting(true);
    setCommandError("");
    try {
      const created = await api.startTraining(newScenarioId);
      setSessions((current) => [created, ...current]);
      setSelectedId(created.id);
    } catch (reason) {
      setCommandError(
        reason instanceof Error ? reason.message : "Не удалось запустить тренировку",
      );
    } finally {
      setStarting(false);
    }
  }

  if (!session) {
    return (
      <section className="empty-state">
        <p className="eyebrow">Самостоятельная тренировка</p>
        <h2>Выберите сценарий</h2>
        <p>Тренировка запустится сразу и будет сопровождаться подсказками.</p>
        <select
          value={newScenarioId}
          onChange={(event) => setNewScenarioId(event.target.value)}
        >
          {scenarios.map((item) => (
            <option key={item.id} value={item.id}>
              {item.title}
            </option>
          ))}
        </select>
        <Button variant="primary" disabled={starting} onClick={() => void startTraining()}>
          {starting ? "Запуск…" : "Начать тренировку"}
        </Button>
        {commandError && <p className="form-error">{commandError}</p>}
      </section>
    );
  }

  const state = session.state;
  const trainingMode = session.mode !== "combat";
  const completedActions = new Set(
    scenario?.expected_actions
      .filter((expected) =>
        session.events.some(
          (event) =>
            event.action === expected.action &&
            actionValueIssue(
              expected,
              event.value,
              scenario.initial_overrides,
            ) === null,
        ),
      )
      .map((item) => item.action) ?? [],
  );
  const nextExpected = scenario?.expected_actions.find(
    (item) => !completedActions.has(item.action),
  );
  const availableActions = trainingMode
    ? (scenario?.expected_actions.map((item) => item.action) ?? [])
    : Object.keys(actionLabels);
  const controls = [...new Set(availableActions)]
    .filter((action) => !setpointActions.has(action))
    .map((action) => ({
    action,
    ...(actionLabels[action] ?? { label: action }),
    }));
  return (
    <div className="console">
      <aside className="session-rail">
        <p className="eyebrow">Самостоятельная работа</p>
        <h3>Как начать</h3>
        <p className="session-rail__hint">
          Выберите ситуацию и нажмите кнопку. В тренировке можно открыть задачу и спросить ИИ-инструктора.
        </p>
        <div className="rail-training-launch">
          <label htmlFor="operator-training-scenario">1. Учебная ситуация</label>
          <select
            id="operator-training-scenario"
            aria-label="Сценарий новой тренировки"
            value={newScenarioId}
            onChange={(event) => setNewScenarioId(event.target.value)}
          >
            {scenarios.map((item) => (
              <option key={item.id} value={item.id}>
                {item.id} · {item.title}
              </option>
            ))}
          </select>
          <Button variant="primary" size="small" disabled={starting} onClick={() => void startTraining()}>
            {starting ? "Запуск…" : "2. Начать тренировку"}
          </Button>
        </div>
        <div className="session-rail__history">
          <strong>Мои прошлые попытки</strong>
          <span>Нажмите на попытку, чтобы открыть её</span>
        </div>
        {sessions.map((item) => (
          <Button
            variant="ghost"
            size="small"
            className={item.id === selectedId ? "session active" : "session"}
            key={item.id}
            onClick={() => {
              setSelectedId(item.id);
              setConfirmAction("");
            }}
          >
            <span>{item.scenario_id}</span>
            <small>
              {formatSessionDate(item.created_at)} · {sessionStatusLabel(item.status)}
              {item.assessment_report
                ? ` · ${item.assessment_report.total_score}/100`
                : ""}
            </small>
          </Button>
        ))}
      </aside>

      <section className="hmi">
        <header className="hmi__header">
          <div>
            <p className="eyebrow">Мнемосхема 10-01 · {session.scenario_id}</p>
            <h2>{scenario?.title ?? "Учебная сессия"}</h2>
          </div>
          <div className="hmi__badges">
            <span className={`connection-state connection-state--${connectionState}`}>
              {connectionState === "connected"
                ? "Данные обновляются"
                : connectionState === "connecting"
                  ? "Подключение…"
                  : "Нет обновления данных"}
            </span>
            <div className="hmi__tools" aria-label="Вспомогательные панели">
              <Button
                variant="ghost"
                size="small"
                className={utilityPanel === "task" ? "is-active" : ""}
                aria-expanded={utilityPanel === "task"}
                aria-controls="operator-utility-panel"
                onClick={() => setUtilityPanel((current) => current === "task" ? null : "task")}
              >
                Задача
              </Button>
              {trainingMode && (
                <Button
                  variant="ghost"
                  size="small"
                  className={utilityPanel === "ai" ? "is-active" : ""}
                  aria-expanded={utilityPanel === "ai"}
                  aria-controls="operator-utility-panel"
                  onClick={() => setUtilityPanel((current) => current === "ai" ? null : "ai")}
                >
                  ИИ-инструктор
                </Button>
              )}
            </div>
            <span className={`mode-pill mode-pill--${session.mode}`}>
              {trainingMode ? "С подсказками" : "Контрольное испытание"}
            </span>
            <div className={`status-pill status-pill--${session.status}`}>
              {sessionStatusLabel(session.status)}
            </div>
          </div>
        </header>

        {utilityPanel && (
          <aside className="operator-utility" id="operator-utility-panel" aria-label={utilityPanel === "task" ? "Задача оператора" : "ИИ-инструктор"}>
            <header className="operator-utility__header">
              <strong>{utilityPanel === "task" ? "Задача оператора" : "ИИ-инструктор"}</strong>
              <Button variant="ghost" size="small" onClick={() => setUtilityPanel(null)}>
                Закрыть
              </Button>
            </header>
            {utilityPanel === "task" && scenario && (
              <section
                className={
                  trainingMode ? "task-brief" : "task-brief task-brief--combat"
                }
              >
            <div className="task-brief__goal">
              <p className="eyebrow">Цель тренировки</p>
              <p>{scenario.description}</p>
              {trainingMode &&
                Object.keys(scenario.success_conditions).length > 0 && (
                <div className="condition-list">
                  <strong>Условия успеха</strong>
                  {Object.entries(scenario.success_conditions).map(([field, target]) => (
                    <span key={field}>{conditionLabel(field, target)}</span>
                  ))}
                </div>
                )}
            </div>
            {trainingMode ? (
              <details className="task-guide">
                <summary>Что сделать и как этого достичь</summary>
                <ol>
                  {scenario.expected_actions.map((item) => (
                    <li
                      key={item.action}
                      className={completedActions.has(item.action) ? "done" : ""}
                    >
                      <div>
                        <strong>{actionLabel(item.action)}</strong>
                        <span>{item.rationale}</span>
                        {actionRequirement(item) && (
                          <span>Целевое воздействие: {actionRequirement(item)}</span>
                        )}
                      </div>
                      <small>
                        {completedActions.has(item.action)
                          ? "Выполнено"
                          : `Выполнить до ${item.max_delay_s} с`}
                      </small>
                    </li>
                  ))}
                </ol>
              </details>
            ) : (
              <div className="combat-notice">
                <strong>Алгоритм действий скрыт</strong>
                <span>
                  Оценивайте сигналы и параметры установки. Испытание завершится
                  автоматически.
                </span>
              </div>
            )}
              </section>
            )}
            {utilityPanel === "ai" && trainingMode && (
              <AIAssistantPanel
                api={api}
                sessionId={session.id}
                running={session.status === "running"}
                state={state}
              />
            )}
          </aside>
        )}

        {session.status === "completed" && session.assessment_report && (
          <>
            <section
              className={`operator-conclusion ${
                session.assessment_report.ready ? "ready" : "repeat"
              }`}
            >
              <div>
                <p className="eyebrow">
                  {session.completion_reason === "instructor"
                    ? "Испытание завершено инструктором"
                    : "Испытание завершено автоматически"}
                </p>
                <h3>
                  {session.assessment_report.ready
                    ? "Результат зачтён"
                    : "Требуется повторная тренировка"}
                </h3>
                <p>
                  {completionReasonLabel(session.completion_reason)}. Итоговая оценка:{" "}
                  <strong>{session.assessment_report.total_score} из 100</strong>.
                </p>
              </div>
              <div className="operator-score">
                {session.assessment_report.total_score}
              </div>
              {session.assessment_report.feedback.length > 0 && (
                <p className="operator-conclusion__feedback">
                  {
                    session.assessment_report.feedback[
                      session.assessment_report.feedback.length - 1
                    ]
                  }
                </p>
              )}
              <Button
                className="operator-conclusion__details"
                variant="ghost"
                size="small"
                aria-expanded={showArchiveDetails}
                onClick={() => setShowArchiveDetails((current) => !current)}
              >
                {showArchiveDetails
                  ? "Скрыть показания и мнемосхему"
                  : "Показать показания и мнемосхему"}
              </Button>
            </section>
            {session.assessment_report.detected_errors.length > 0 && (
              <AIExplanationPanel api={api} sessionId={session.id} />
            )}
          </>
        )}

        {(session.status !== "completed" || showArchiveDetails) &&
          (session.command_feedback || commandError || pendingAction) && (
          <section
            className={`command-feedback ${
              commandError || session.command_feedback?.accepted === false
                ? "command-feedback--error"
                : ""
            }`}
            aria-live="polite"
          >
            <div className="command-feedback__icon">
              {pendingAction ? "…" : commandError ? "!" : "✓"}
            </div>
            <div>
              <strong>
                {pendingAction
                  ? `Выполняется: ${actionLabel(pendingAction)}`
                  : commandError
                    ? "Команда не выполнена"
                    : actionLabel(session.command_feedback?.action ?? "")}
              </strong>
              <p>
                {pendingAction
                  ? "Команда передана в динамическую модель."
                  : commandError || session.command_feedback?.message}
              </p>
              {session.command_feedback?.effects.map((effect) => (
                <span key={effect}>{effect}</span>
              ))}
              {trainingMode &&
                !pendingAction &&
                session.command_feedback?.next_hint && (
                  <small>
                    {humanizeHint(session.command_feedback.next_hint)}
                  </small>
                )}
            </div>
          </section>
        )}

        {trainingMode &&
          session.status === "running" &&
          !session.command_feedback &&
          nextExpected && (
            <section className="training-hint">
              <span>Рекомендуемый первый шаг</span>
              <strong>{actionLabel(nextExpected.action)}</strong>
              <p>{nextExpected.rationale}</p>
            </section>
          )}

        {(session.status !== "completed" || showArchiveDetails) && <>
        <div className="alarm-strip">
          <strong>СОБЫТИЯ</strong>
          {state.alarms.length ? (
            state.alarms.map((alarm) => <span key={alarm}>{alarmLabel(alarm)}</span>)
          ) : (
            <span className="alarm-strip__clear">Аварий нет</span>
          )}
        </div>

        <div className="metrics-grid">
          <MetricCard
            label="Расход сырья"
            value={state.feed_flow_m3_h.toFixed(0)}
            unit="м³/ч"
            state={state.feed_flow_m3_h < 400 ? "alarm" : "normal"}
          />
          <MetricCard
            label="Выход ценных продуктов"
            value={state.valuable_product_yield_pct.toFixed(1)}
            unit="%"
            state={state.valuable_product_yield_pct < 60 ? "warning" : "normal"}
          />
          <MetricCard
            label="Индекс качества"
            value={state.product_quality_index.toFixed(1)}
            unit="/100"
            state={state.product_quality_index < 85 ? "alarm" : "normal"}
          />
          <MetricCard
            label="Соли после ЭЛОУ"
            value={state.elou_out_salt_mg_l.toFixed(2)}
            unit="мг/л"
            state={state.elou_out_salt_mg_l > 5 ? "alarm" : "normal"}
          />
          <MetricCard
            label="Вода после ЭЛОУ"
            value={state.elou_out_water_pct.toFixed(3)}
            unit="%"
            state={state.elou_out_water_pct > 0.15 ? "alarm" : "normal"}
          />
          <MetricCard
            label="Давление К-1"
            value={state.column_pressure_bar.toFixed(2)}
            unit="бар"
            state={state.column_pressure_bar > 4.5 ? "alarm" : "normal"}
          />
        </div>

        <div className="process-layout">
          <div className="process-map process-map--elou">
            <header className="process-map__header">
              <div>
                <p className="eyebrow">Технологическая схема</p>
                <strong>ЭЛОУ-АВТ · основной поток</strong>
              </div>
              <div className="process-legend">
                <span><i className="legend-run" /> В работе</span>
                <span><i className="legend-flow" /> Нефть</span>
                <span><i className="legend-water" /> Вода</span>
              </div>
            </header>

            <div className="process-flow">
              <div className="process-node">
                <span className="instrument-tag">FT-101 · {state.feed_flow_m3_h.toFixed(0)}</span>
                <div className={`equipment pump ${state.feed_pump_running ? "equipment--run" : "equipment--stop"}`}>
                  <span>Н-1</span>
                  <strong>{state.feed_pump_running ? "РАБОТА" : "СТОП"}</strong>
                </div>
                <small>Сырьевой насос</small>
              </div>
              <div className="process-connector"><span>НЕФТЬ</span></div>
              <div className="process-node">
                <span className="instrument-tag">TT-112 · {state.elou_in_temp_c.toFixed(1)}°C</span>
                <div className="equipment exchanger"><span>Т-1</span><strong>НАГРЕВ</strong></div>
                <small>Теплообменники</small>
              </div>
              <div className="process-connector process-connector--water"><span>H₂O</span></div>
              <div className="process-node">
                <span className="instrument-tag">LT-201 · {state.interface_level_pct.toFixed(0)}%</span>
                <div className="equipment vessel desalter"><span>Э-1</span><strong>{state.desalter_voltage_pct.toFixed(0)}% U</strong></div>
                <small>Электродегидратор I</small>
              </div>
              <div className="process-connector"><span>{state.elou_out_salt_mg_l.toFixed(1)} мг/л</span></div>
              <div className="process-node">
                <span className="instrument-tag">AT-221 · {state.elou_out_water_pct.toFixed(3)}%</span>
                <div className="equipment vessel desalter"><span>Э-2</span><strong>ОБЕССОЛ.</strong></div>
                <small>Электродегидратор II</small>
              </div>
              <div className="process-connector process-connector--hot"><span>ТОПЛИВО</span></div>
              <div className="process-node">
                <span className="instrument-tag">TT-301 · {state.furnace_out_temp_c.toFixed(0)}°C</span>
                <div className={`equipment furnace ${state.furnace_trip ? "equipment--trip" : "equipment--run"}`}>
                  <span>П-1</span><strong>{state.furnace_trip ? "ПАЗ" : `${state.furnace_fuel_pct.toFixed(0)}%`}</strong>
                </div>
                <small>Печь атмосферного блока</small>
              </div>
              <div className="process-connector process-connector--hot"><span>ПАРОЖИДК.</span></div>
              <div className="process-node process-node--column">
                <span className="instrument-tag">PT-401 · {state.column_pressure_bar.toFixed(2)} бар</span>
                <div className="equipment column"><span>К-1</span><strong>{state.column_bottom_level_pct.toFixed(0)}% куб</strong></div>
                <small>Атмосферная колонна</small>
                <div className="column-products">
                  <span>БЕНЗИН</span><span>КЕРОСИН</span><span>ДТ</span><span>МАЗУТ</span>
                </div>
              </div>
            </div>

            <footer className="process-caption">
              <span>Сырьё</span><span>Секция ЭЛОУ</span><span>Атмосферная перегонка</span>
            </footer>
          </div>

          <div className="trend-card">
            <div>
              <p className="eyebrow">Тренд</p>
              <h3>Качество обессоливания</h3>
            </div>
            <svg viewBox="0 0 110 45" aria-label="Тренд солей">
              <line x1="0" y1="25" x2="110" y2="25" />
              <polyline points={trend} />
            </svg>
            <small>Порог соли: 5 мг/л · обновление 500 мс</small>
          </div>
        </div>

        {session.status !== "completed" && <div className="control-panel">
          <SetpointControl id="feed" label="Расход сырья" value={state.feed_flow_m3_h} min={0} max={1300} step={25} unit=" м³/ч" disabled={session.status !== "running" || Boolean(pendingAction)} onCommit={(value) => void command("set_feed", value)} />
          <SetpointControl id="fuel" label="Топливо печи" value={state.furnace_fuel_pct} min={0} max={100} step={5} unit="%" disabled={session.status !== "running" || Boolean(pendingAction)} onCommit={(value) => void command("set_furnace_fuel", value)} />
          <SetpointControl id="water" label="Промывная вода" value={state.wash_water_pct} min={0} max={12} step={0.5} unit="%" decimals={1} disabled={session.status !== "running" || Boolean(pendingAction)} onCommit={(value) => void command("set_wash_water", value)} />
          <SetpointControl id="demulsifier" label="Деэмульгатор" value={state.demulsifier_pct} min={0} max={150} step={5} unit="%" disabled={session.status !== "running" || Boolean(pendingAction)} onCommit={(value) => void command("set_demulsifier", value)} />
          <div className="action-grid">
            <p>
              {trainingMode
                ? "Действия по текущей задаче"
                : "Все доступные команды оператора"}
            </p>
            {controls.map((control) => (
              <Button
                key={control.action}
                variant={control.danger ? "danger" : "secondary"}
                disabled={session.status !== "running" || Boolean(pendingAction)}
                onClick={() => {
                  if (control.danger && confirmAction !== control.action) {
                    setConfirmAction(control.action);
                    return;
                  }
                  setConfirmAction("");
                  void command(control.action);
                }}
              >
                {pendingAction === control.action
                  ? `${control.label} · выполняется`
                  : confirmAction === control.action
                    ? `Подтвердить: ${control.label}`
                  : control.label}
              </Button>
            ))}
          </div>
        </div>}
        </>}
      </section>
    </div>
  );
}

function humanizeHint(hint: string): string {
  const match = hint.match(/^Следующий шаг: ([^.]+)\. (.*)$/);
  if (!match) return hint;
  return `Следующий шаг: ${actionLabel(match[1])}. ${match[2]}`;
}

function completionReasonLabel(
  reason: TrainingSession["completion_reason"],
): string {
  const labels = {
    success: "Достигнуты условия успешного завершения",
    critical_action: "Зафиксировано критически недопустимое действие",
    timeout: "Истёк норматив времени",
    instructor: "Испытание завершено инструктором",
  };
  return reason ? labels[reason] : "Сессия завершена";
}

function formatSessionDate(value: string): string {
  const date = new Date(value);
  return Number.isNaN(date.getTime())
    ? "Дата неизвестна"
    : date.toLocaleDateString("ru-RU", { day: "2-digit", month: "2-digit" });
}
