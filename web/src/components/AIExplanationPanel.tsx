import { useEffect, useState } from "react";

import type { ApiClient } from "../api";
import { actionLabel, actionLabels } from "../training";
import type { AIExplanation } from "../types";
import { Button } from "./Button";

interface Props {
  api: ApiClient;
  sessionId: string;
}

function humanizeTechnicalTerms(text: string): string {
  return Object.keys(actionLabels)
    .sort((left, right) => right.length - left.length)
    .reduce(
      (result, action) => result.replaceAll(action, actionLabel(action)),
      text,
    );
}

export function AIExplanationPanel({ api, sessionId }: Props) {
  const [explanation, setExplanation] = useState<AIExplanation | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    setExplanation(null);
    setError("");
  }, [sessionId]);

  async function explain() {
    setLoading(true);
    setError("");
    try {
      setExplanation(await api.explainErrors(sessionId));
    } catch (reason) {
      setError(
        reason instanceof Error ? reason.message : "Не удалось сформировать разбор",
      );
    } finally {
      setLoading(false);
    }
  }

  return (
    <section className="ai-explanation" aria-live="polite">
      <header>
        <div>
          <p className="eyebrow">Разбор результата</p>
          <h3>Почему получилась такая оценка</h3>
          <p className="ai-explanation__scope">
            Объясняет выводы оценщика по журналу событий и не управляет установкой.
          </p>
        </div>
        <Button variant="secondary" size="small" disabled={loading} onClick={() => void explain()}>
          {loading
            ? "Анализ…"
            : explanation
              ? "Обновить разбор"
              : "Объяснить результат"}
        </Button>
      </header>

      {error && <p className="form-error">{error}</p>}
      {explanation && (
        <div className="ai-explanation__content">
          <div className="ai-explanation__meta">
            <span>Уверенность: {Math.round(explanation.confidence * 100)}%</span>
          </div>
          <p>{humanizeTechnicalTerms(explanation.summary)}</p>
          <div className="ai-explanation__columns">
            <div>
              <strong>Возможные последствия</strong>
              <ul>
                {explanation.consequences.map((item) => (
                  <li key={item}>{humanizeTechnicalTerms(item)}</li>
                ))}
              </ul>
            </div>
            <div>
              <strong>Правильная последовательность</strong>
              <ol>
                {explanation.correct_sequence.map((item) => (
                  <li key={item}>{humanizeTechnicalTerms(item)}</li>
                ))}
              </ol>
            </div>
          </div>
          <details>
            <summary>Проверяемые основания</summary>
            {explanation.evidence.map((item) => (
              <p key={`${item.source_id}-${item.fact}`}>
                <code>{item.source_id}</code> — {humanizeTechnicalTerms(item.fact)}
              </p>
            ))}
            <small>
              Способ формирования: {explanation.provider === "llm"
                ? `языковая модель ${explanation.model_alias}`
                : "проверяемый резервный алгоритм"}. Версия правил: {explanation.policy_version}.
            </small>
          </details>
        </div>
      )}
    </section>
  );
}
