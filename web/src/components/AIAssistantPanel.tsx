import { useEffect, useState } from "react";

import type { ApiClient } from "../api";
import type {
  EarlyWarningReport,
  OperatingRecommendation,
  ProcessState,
  TrainingAnswer,
} from "../types";
import { Button } from "./Button";

interface Props {
  api: ApiClient;
  sessionId: string;
  running: boolean;
  state: ProcessState;
}

const parameterLabels: Record<string, string> = {
  column_pressure_bar: "Давление колонны",
  elou_out_salt_mg_l: "Содержание солей после ЭЛОУ",
  elou_out_water_pct: "Содержание воды после ЭЛОУ",
  furnace_out_temp_c: "Температура на выходе печи",
  interface_level_pct: "Межфазный уровень",
  column_bottom_level_pct: "Уровень куба колонны",
};

const suggestedQuestions = [
  "Почему меняются текущие параметры?",
  "Какой сигнал первым показал отклонение?",
  "Что проверить перед следующим действием?",
];

export function AIAssistantPanel({ api, sessionId, running, state }: Props) {
  const [question, setQuestion] = useState("");
  const [answer, setAnswer] = useState<TrainingAnswer | null>(null);
  const [warning, setWarning] = useState<EarlyWarningReport | null>(null);
  const [warningState, setWarningState] = useState<
    "loading" | "ready" | "unavailable"
  >("loading");
  const [optimization, setOptimization] = useState<OperatingRecommendation | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let active = true;
    setWarning(null);
    setWarningState(running ? "loading" : "ready");
    if (!running) return () => { active = false; };
    const refresh = async () => {
      try {
        const next = await api.earlyWarning(sessionId);
        if (active) {
          setWarning(next);
          setWarningState("ready");
        }
      } catch {
        if (active) setWarningState("unavailable");
      }
    };
    void refresh();
    const timer = window.setInterval(() => void refresh(), 5000);
    return () => {
      active = false;
      window.clearInterval(timer);
    };
  }, [api, running, sessionId]);

  async function ask(nextQuestion = question) {
    if (!nextQuestion.trim()) return;
    setQuestion(nextQuestion);
    setBusy(true);
    setError("");
    try {
      setAnswer(await api.askInstructor(sessionId, nextQuestion.trim()));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Помощник временно недоступен");
    } finally {
      setBusy(false);
    }
  }

  async function optimize() {
    setBusy(true);
    setError("");
    try {
      setOptimization(await api.optimization(sessionId));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Расчёт временно недоступен");
    } finally {
      setBusy(false);
    }
  }

  const primaryWarning = warning?.warnings[0];

  return (
    <section className="ai-copilot ai-copilot--friendly">
      <header>
        <div>
          <p className="eyebrow">{running ? "Помощник по текущей тренировке" : "Разбор завершённой тренировки"}</p>
          <h3>{running ? "Разобраться в ситуации" : "Разобрать принятые решения"}</h3>
          <p>Задайте вопрос обычными словами. Ответ будет основан на сценарии, показаниях и проверенных материалах.</p>
        </div>
        <span className="assistant-safety">Не управляет установкой</span>
      </header>

      {running && (
        <div className={`situation-forecast ${primaryWarning ? "situation-forecast--warning" : ""} ${warningState === "unavailable" ? "situation-forecast--unavailable" : ""}`}>
          <span className="situation-forecast__icon">
            {warningState === "loading" ? "…" : warningState === "unavailable" ? "?" : primaryWarning ? "!" : "✓"}
          </span>
          <div>
            {warningState === "loading" ? (
              <><strong>Прогноз рассчитывается</strong><p>Проверяем последние показания тренажёра.</p></>
            ) : warningState === "unavailable" ? (
              <><strong>Прогноз временно недоступен</strong><p>Не считайте отсутствие прогноза подтверждением безопасного режима.</p></>
            ) : primaryWarning ? (
              <>
                <strong>Возможное отклонение впереди</strong>
                <p>
                  {parameterLabels[primaryWarning.parameter] ?? primaryWarning.parameter} может достичь предела
                  {primaryWarning.time_to_limit_s != null ? ` примерно через ${primaryWarning.time_to_limit_s} с` : ""}.
                  Вероятность — {Math.round(primaryWarning.probability * 100)}%.
                </p>
              </>
            ) : (
              <><strong>Негативный тренд не обнаружен</strong><p>Прогноз обновляется по последним доступным показаниям.</p></>
            )}
          </div>
          {warningState === "ready" && warning && warning.warnings.length > 1 && (
            <details><summary>Ещё {warning.warnings.length - 1}</summary>{warning.warnings.slice(1).map((item) => <p key={item.parameter}>{parameterLabels[item.parameter] ?? item.parameter}: риск {Math.round(item.probability * 100)}%</p>)}</details>
          )}
        </div>
      )}

      <div className="assistant-suggestions">
        <span>Частые вопросы</span>
        {suggestedQuestions.map((item) => (
          <button key={item} disabled={busy} onClick={() => void ask(item)}>{item}</button>
        ))}
      </div>

      <div className="ai-copilot__question">
        <textarea
          aria-label="Вопрос виртуальному инструктору"
          placeholder="Например: почему сейчас растёт давление колонны?"
          value={question}
          onChange={(event) => setQuestion(event.target.value)}
        />
        <Button disabled={busy || !question.trim()} onClick={() => void ask()}>
          {busy ? "Ищу ответ…" : "Получить объяснение"}
        </Button>
      </div>

      {error && <p className="form-error">{error}</p>}
      {answer && (
        <article className="ai-copilot__answer">
          <div className="assistant-answer-title"><span>Ответ</span><small>Уверенность {Math.round(answer.confidence * 100)}%</small></div>
          <p>{answer.answer}</p>
          <details>
            <summary>На основании чего сформирован ответ</summary>
            {answer.evidence.map((item) => <p key={item.source_id}><strong>{item.source_id}</strong> — {item.fact}</p>)}
            <small>{answer.provider === "llm" ? "Сформировано языковой моделью и проверено по источникам" : "Показан безопасный резервный ответ"}</small>
          </details>
        </article>
      )}

      {running && <div className="economy-check">
        <div><strong>Экономичность режима</strong><p>Сравните текущие уставки с безопасным расчётным ориентиром.</p></div>
        <Button size="small" variant="secondary" disabled={busy} onClick={() => void optimize()}>
          {optimization ? "Пересчитать" : "Проверить режим"}
        </Button>
      </div>}
      {running && optimization && (
        <div className="economy-result">
          <div><span>Подача сырья</span><strong>{state.feed_flow_m3_h.toFixed(0)} → {optimization.feed_flow_m3_h} м³/ч</strong></div>
          <div><span>Топливо печи</span><strong>{state.furnace_fuel_pct.toFixed(0)} → {optimization.furnace_fuel_pct}%</strong></div>
          <div><span>Прогноз выхода</span><strong>{optimization.predicted_yield_pct}%</strong></div>
          <div><span>Прогноз качества</span><strong>{optimization.predicted_quality_index}/100</strong></div>
          <p>Это учебный ориентир MiFi, а не команда для реальной установки.</p>
        </div>
      )}
    </section>
  );
}
