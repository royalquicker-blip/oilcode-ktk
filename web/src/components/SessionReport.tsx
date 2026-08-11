import type { ApiClient } from "../api";
import type { Scenario, TrainingSession } from "../types";
import {
  actionLabel,
  actionRequirement,
  actionValueIssue,
  conditionLabel,
} from "../training";
import { AIExplanationPanel } from "./AIExplanationPanel";

interface Props {
  api: ApiClient;
  session: TrainingSession;
  scenario?: Scenario;
}

const competencyLabels: Record<string, string> = {
  communication: "Коммуникация",
  diagnostics: "Диагностика",
  process_control: "Управление процессом",
  quality: "Контроль качества",
  safety: "Промышленная безопасность",
  documentation: "Документирование",
  economic_operation: "Экономичное ведение",
  effectiveness: "Достижение результата",
  efficiency: "Эффективность воздействия",
  predictive_safety: "Предупреждение рисков",
};

function humanizeError(error: string): string {
  const rules: Array<[string, string]> = [
    ["Пропущено действие: ", "Не выполнено: "],
    ["Нарушена последовательность: ", "Нарушен порядок действий: "],
    ["Критически неверное действие: ", "Опасное действие: "],
    ["Неэффективное действие: ", "Неэффективное воздействие: "],
  ];
  for (const [prefix, replacement] of rules) {
    if (error.startsWith(prefix)) {
      return `${replacement}${actionLabel(error.slice(prefix.length))}`;
    }
  }
  return error;
}

export function SessionReport({ api, session, scenario }: Props) {
  const report = session.assessment_report;
  if (!report) return null;

  const expected = scenario?.expected_actions ?? [];
  const completed = expected.filter((item) =>
    session.events.some(
      (event) =>
        event.action === item.action &&
        actionValueIssue(item, event.value, scenario?.initial_overrides ?? {}) === null,
    ),
  ).length;
  const onTime = expected.filter((item) =>
    session.events.some(
      (event) =>
        event.action === item.action &&
        event.at_s <= item.max_delay_s &&
        actionValueIssue(item, event.value, scenario?.initial_overrides ?? {}) === null,
    ),
  ).length;
  const completion = expected.length
    ? Math.round((completed / expected.length) * 100)
    : 0;
  const rationales = new Set(expected.map((item) => item.rationale));
  const usefulFeedback = [...new Set(report.feedback)].filter(
    (item) => !rationales.has(item),
  );

  return (
    <section className="report-card report-card--detailed">
      <header className="report-summary">
        <div className={`score ${report.ready ? "score--ready" : ""}`}>
          <strong>{report.total_score}</strong>
          <span>из 100</span>
        </div>
        <div className="report-title">
          <p className="eyebrow">Итоговый отчёт · {session.scenario_id}</p>
          <h2>{report.ready ? "Сценарий зачтён" : "Нужно повторить"}</h2>
          <p>
            {scenario?.title ?? "Учебная сессия"} · обучаемый{" "}
            <strong>{session.trainee_id}</strong>
          </p>
          <small>
            Режим: {session.mode === "combat" ? "контрольное испытание" : "тренировка с подсказками"}
            {session.completion_reason
              ? ` · завершение: ${completionReasonLabel(session.completion_reason)}`
              : ""}
          </small>
          {scenario?.source_ref && (
            <small className="report-source">
              Основание сценария: {scenario.source_ref}
            </small>
          )}
        </div>
        <span className={`report-verdict ${report.ready ? "ready" : "repeat"}`}>
          {report.ready ? "ГОТОВ" : "ПОВТОРИТЬ"}
        </span>
      </header>

      <div className="report-kpis">
        <div>
          <span>Выполнено шагов</span>
          <strong>
            {completed} / {expected.length}
          </strong>
        </div>
        <div>
          <span>В срок</span>
          <strong>
            {onTime} / {expected.length}
          </strong>
        </div>
        <div>
          <span>Ошибки</span>
          <strong>{report.detected_errors.length}</strong>
        </div>
        <div>
          <span>Длительность</span>
          <strong>{session.state.elapsed_s.toFixed(1)} с</strong>
        </div>
        <div className="report-progress">
          <span style={{ width: `${completion}%` }} />
        </div>
      </div>

      <div className="report-section report-section--errors">
        <h3>Ключевые ошибки</h3>
        {report.detected_errors.length ? (
          <ul className="error-list">
            {report.detected_errors.map((error) => (
              <li key={error}>{humanizeError(error)}</li>
            ))}
          </ul>
        ) : (
          <p className="success-note">Критических ошибок и пропусков нет.</p>
        )}
      </div>

      <div className="report-section report-section--steps">
        <h3>Разбор обязательных шагов</h3>
        <ol className="step-review">
          {expected.map((item) => {
            const attempts = session.events.filter(
              (eventItem) => eventItem.action === item.action,
            );
            const event = attempts.find(
              (attempt) =>
                actionValueIssue(
                  item,
                  attempt.value,
                  scenario?.initial_overrides ?? {},
                ) === null,
            );
            const lastAttempt = attempts.at(-1);
            const issue = !event && lastAttempt
              ? actionValueIssue(
                  item,
                  lastAttempt.value,
                  scenario?.initial_overrides ?? {},
                )
              : null;
            const corrected = Boolean(event && attempts[0] !== event);
            const timely = event ? event.at_s <= item.max_delay_s : false;
            return (
              <li key={item.action} className={event && timely ? "done" : "missed"}>
                <div>
                  <strong>{actionLabel(item.action)}</strong>
                  <span>{item.rationale}</span>
                  {actionRequirement(item) && (
                    <span>Критерий: {actionRequirement(item)}</span>
                  )}
                </div>
                <small>
                  {event
                    ? `${event.at_s.toFixed(1)} с · лимит ${item.max_delay_s} с${corrected ? " · исправлено после неудачной попытки" : ""}`
                    : issue
                      ? `Неэффективно: ${issue}`
                      : "Не выполнено"}
                </small>
              </li>
            );
          })}
        </ol>
      </div>

      <div className="report-section report-section--timeline">
        <h3>Хронология действий</h3>
        {session.events.length ? (
          <div className="event-log">
            {session.events.map((event, index) => (
              <div key={`${event.created_at}-${index}`}>
                <time>{event.at_s.toFixed(1)} с</time>
                <strong>{actionLabel(event.action)}</strong>
                <span>
                  {event.value !== null && event.value !== undefined
                    ? `Значение: ${String(event.value)} · `
                    : ""}
                  {event.actor_id}
                </span>
              </div>
            ))}
          </div>
        ) : (
          <p>Обучаемый не выполнил ни одного действия.</p>
        )}
      </div>

      <div className="report-section report-section--competencies">
        <h3>Профиль компетенций</h3>
        <div className="competencies">
          {report.competencies.map((item) => (
            <div key={item.competency}>
              <span>{competencyLabels[item.competency] ?? item.competency}</span>
              <strong>{item.score}</strong>
              <i>
                <b style={{ width: `${item.score}%` }} />
              </i>
            </div>
          ))}
        </div>
        {usefulFeedback.length > 0 && (
          <div className="report-conclusion">
            <strong>Вывод инструктора</strong>
            {usefulFeedback.map((item) => (
              <p key={item}>{item}</p>
            ))}
          </div>
        )}
        {report.recommended_scenario_id && (
          <p className="recommendation">
            Следующая тренировка:{" "}
            <strong>{report.recommended_scenario_id}</strong>
          </p>
        )}
      </div>

      <div className="report-section report-section--performance">
        <h3>Объективные показатели работы оператора</h3>
        <div className="performance-kpis">
          <div><span>Обнаружение</span><strong>{formatSeconds(report.performance_metrics.detection_time_s)}</strong></div>
          <div><span>Восстановление</span><strong>{formatSeconds(report.performance_metrics.recovery_time_s)}</strong></div>
          <div><span>Пропуски</span><strong>{report.performance_metrics.missed_actions}</strong></div>
          <div><span>Лишние действия</span><strong>{report.performance_metrics.unnecessary_actions}</strong></div>
          <div><span>Интеграл отклонения</span><strong>{report.performance_metrics.deviation_integral}</strong></div>
          <div><span>Потери продукта</span><strong>{report.performance_metrics.product_loss_t} т</strong></div>
          <div><span>Лишняя энергия</span><strong>{report.performance_metrics.extra_energy_kwh} кВт·ч</strong></div>
          <div><span>Риск безопасности</span><strong>{report.performance_metrics.safety_risk_points}/100</strong></div>
        </div>
      </div>

      {report.detected_errors.length > 0 && (
        <AIExplanationPanel api={api} sessionId={session.id} />
      )}

      {scenario && Object.keys(scenario.success_conditions).length > 0 && (
        <div className="report-section report-section--targets">
          <h3>Целевые условия сценария</h3>
          <div className="target-chips">
            {Object.entries(scenario.success_conditions).map(([field, target]) => (
              <span key={field}>{conditionLabel(field, target)}</span>
            ))}
          </div>
        </div>
      )}
    </section>
  );
}

function formatSeconds(value: number | null | undefined): string {
  return value == null ? "Нет данных" : `${value} с`;
}

function completionReasonLabel(
  reason: NonNullable<TrainingSession["completion_reason"]>,
): string {
  return {
    success: "условия достигнуты",
    critical_action: "критическое действие",
    timeout: "тайм-аут",
    instructor: "инструктор",
  }[reason];
}
