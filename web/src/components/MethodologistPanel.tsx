import { useEffect, useMemo, useState } from "react";

import type { ApiClient } from "../api";
import type {
  KnowledgeDocument,
  LearningProfile,
  Scenario,
  ScenarioDraft,
  TrainingSession,
  UserAccount,
} from "../types";
import { actionLabel } from "../training";
import { Button } from "./Button";
import { SessionReport } from "./SessionReport";

interface Props {
  api: ApiClient;
  accounts: UserAccount[];
  scenarios: Scenario[];
  initialSessions: TrainingSession[];
  currentUsername?: string;
  readOnly?: boolean;
}

type Section = "reports" | "knowledge" | "scenarios";
type Difficulty = "junior" | "middle" | "experienced";

const competencyLabels: Record<string, string> = {
  communication: "Коммуникация",
  diagnostics: "Диагностика",
  documentation: "Документирование",
  economic_operation: "Экономичное ведение",
  effectiveness: "Достижение результата",
  efficiency: "Эффективность действий",
  predictive_safety: "Предупреждение рисков",
  process_control: "Управление процессом",
  quality: "Контроль качества",
  safety: "Промышленная безопасность",
};

const trendLabels = {
  improving: "Результат растёт",
  stable: "Стабильный результат",
  declining: "Нужна поддержка",
  insufficient_data: "Недостаточно попыток",
};

function competencyTrendLabel(score: number, trend: keyof typeof trendLabels): string {
  if (score < 40 && trend === "stable") return "Нужна поддержка";
  return trendLabels[trend];
}

const difficultyOptions: Array<{
  id: Difficulty;
  title: string;
  description: string;
  faults: number;
}> = [
  { id: "junior", title: "Начальный", description: "Одна неисправность и явные признаки", faults: 1 },
  { id: "middle", title: "Продвинутый", description: "Два связанных отклонения", faults: 2 },
  { id: "experienced", title: "Экспертный", description: "Цепочка событий со скрытой причиной", faults: 4 },
];

const incidentExamples = [
  "Снижение эффективности теплообменника приводит к росту нагрузки печи.",
  "Изменение состава сырья ухудшает обессоливание и качество продукта.",
  "Потеря охлаждения вызывает постепенный рост давления колонны.",
];

const draftStatusLabels = {
  draft: "Черновик",
  review: "Нужна проверка второго специалиста",
  approved: "Готов к назначению",
  rejected: "Отклонён",
};

const disturbanceLabels: Record<string, string> = {
  column_water_breakthrough: "Прорыв воды в колонну",
  cooling_loss: "Потеря охлаждения",
  demulsifier_loss: "Прекращение подачи деэмульгатора",
  feed_loss: "Прекращение подачи сырья",
  feed_water_increase: "Рост содержания воды в сырье",
  furnace_coil_overheat: "Перегрев змеевика печи",
  instrument_air_loss: "Прекращение воздуха КИП",
  power_loss: "Отключение электроэнергии",
  pump_seal_leak: "Утечка через уплотнение насоса",
  steam_loss: "Прекращение подачи пара",
  ventilation_failure: "Отказ вентиляции",
};

function humanizeCompetencies(text: string): string {
  return Object.entries(competencyLabels).reduce(
    (result, [key, label]) => result.replaceAll(key, label.toLocaleLowerCase("ru-RU")),
    text,
  );
}

export function MethodologistPanel({
  api,
  accounts,
  scenarios,
  initialSessions,
  currentUsername,
  readOnly = false,
}: Props) {
  const trainees = accounts.filter((account) =>
    account.roles.some((role) => role === "operator" || role === "field_operator"),
  );
  const [section, setSection] = useState<Section>("reports");
  const [sessions, setSessions] = useState(initialSessions);
  const [traineeId, setTraineeId] = useState(trainees[0]?.username ?? "");
  const [reportSessionId, setReportSessionId] = useState("");
  const [profile, setProfile] = useState<LearningProfile | null>(null);
  const [drafts, setDrafts] = useState<ScenarioDraft[]>([]);
  const [documents, setDocuments] = useState<KnowledgeDocument[]>([]);
  const [incident, setIncident] = useState("");
  const [sourceRef, setSourceRef] = useState("OilCode: утверждённый каталог сценариев");
  const [difficulty, setDifficulty] = useState<Difficulty>("middle");
  const [documentType, setDocumentType] = useState("regulation");
  const [documentTitle, setDocumentTitle] = useState("");
  const [documentSection, setDocumentSection] = useState("");
  const [documentText, setDocumentText] = useState("");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");

  useEffect(() => {
    const timer = window.setInterval(() => {
      void api.sessions().then(setSessions).catch(() => undefined);
    }, 1500);
    return () => window.clearInterval(timer);
  }, [api]);

  useEffect(() => {
    if (readOnly) return;
    if (typeof api.knowledgeDocuments !== "function") return;
    void api.knowledgeDocuments().then(setDocuments).catch(() => setDocuments([]));
  }, [api, readOnly]);

  useEffect(() => {
    if (!traineeId || typeof api.learningProfile !== "function") return;
    void api.learningProfile(traineeId).then(setProfile).catch(() => setProfile(null));
  }, [api, sessions, traineeId]);

  useEffect(() => {
    if (readOnly) return;
    if (typeof api.scenarioDrafts !== "function") return;
    void api.scenarioDrafts().then(setDrafts).catch(() => setDrafts([]));
  }, [api, readOnly]);

  const completed = useMemo(
    () => sessions.filter(
      (session) => session.trainee_id === traineeId && Boolean(session.assessment_report),
    ),
    [sessions, traineeId],
  );
  const selected = completed.find((session) => session.id === reportSessionId);
  const approvedDocuments = documents.filter((document) => document.approved);
  const average = completed.length
    ? Math.round(completed.reduce(
      (total, session) => total + (session.assessment_report?.total_score ?? 0), 0,
    ) / completed.length)
    : 0;

  function beginAction(nextSection: Section) {
    setSection(nextSection);
    setError("");
    setMessage("");
  }

  async function createDraft() {
    setError("");
    setMessage("");
    const selectedDifficulty = difficultyOptions.find((item) => item.id === difficulty)!;
    try {
      const draft = await api.createScenarioDraft({
        incident_description: incident.trim(),
        difficulty,
        source_refs: [sourceRef],
        target_competencies: profile?.weak_competencies ?? [],
        fault_count: selectedDifficulty.faults,
      });
      setDrafts((current) => [draft, ...current]);
      setIncident("");
      setMessage("Черновик создан. Теперь его должен проверить другой методолог или администратор.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Не удалось создать черновик");
    }
  }

  async function reviewDraft(draftId: string, approve: boolean) {
    setError("");
    try {
      const update = await api.reviewScenarioDraft(draftId, approve);
      setDrafts((current) => current.map((item) => item.id === update.id ? update : item));
      setMessage(approve ? "Сценарий проверен и опубликован." : "Черновик отклонён.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Не удалось сохранить решение");
    }
  }

  async function createDocument() {
    setError("");
    setMessage("");
    try {
      const document = await api.createKnowledgeDocument({
        source_id: `${documentType}:${Date.now().toString(36)}`,
        title: documentSection.trim()
          ? `${documentTitle.trim()} · ${documentSection.trim()}`
          : documentTitle.trim(),
        text: documentText.trim(),
      });
      setDocuments((current) => [document, ...current]);
      setDocumentTitle("");
      setDocumentSection("");
      setDocumentText("");
      setMessage("Материал сохранён. Попросите другого методолога или администратора проверить его.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Не удалось добавить материал");
    }
  }

  async function approveDocument(documentId: string) {
    setError("");
    try {
      const update = await api.approveKnowledgeDocument(documentId);
      setDocuments((current) => current.map((item) => item.id === update.id ? update : item));
      setMessage("Материал утверждён. Виртуальный инструктор уже может использовать его.");
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Не удалось согласовать материал");
    }
  }

  return (
    <div className="methodologist-layout methodologist-layout--guided">
      <section className="methodologist-home">
        <div>
          <p className="eyebrow">{readOnly ? "Рабочее место аудитора" : "Рабочее место методолога"}</p>
          <h1>{readOnly ? "Результаты и журнал обучения" : "Что вы хотите сделать?"}</h1>
          <p>{readOnly ? "Просмотр результатов без возможности изменить учебные материалы." : "Выберите задачу — система покажет только нужные поля и следующий шаг."}</p>
        </div>
        {!readOnly && <nav className="methodologist-actions" aria-label="Задачи методолога">
          <button aria-current={section === "reports" ? "page" : undefined} className={section === "reports" ? "active" : ""} onClick={() => beginAction("reports")}>
            <span>1</span><strong>Проверить результаты</strong><small>Оценки, слабые навыки и план обучения</small>
          </button>
          <button aria-current={section === "knowledge" ? "page" : undefined} className={section === "knowledge" ? "active" : ""} onClick={() => beginAction("knowledge")}>
            <span>2</span><strong>Добавить знания</strong><small>Регламент, инструкция или описание P&amp;ID</small>
          </button>
          <button aria-current={section === "scenarios" ? "page" : undefined} className={section === "scenarios" ? "active" : ""} onClick={() => beginAction("scenarios")}>
            <span>3</span><strong>Создать тренировку</strong><small>Описать ситуацию и получить безопасный черновик</small>
          </button>
        </nav>}
      </section>

      {message && <div className="workflow-message workflow-message--success"><strong>Готово</strong><span>{message}</span></div>}
      {error && <div className="workflow-message workflow-message--error"><strong>Нужно исправить</strong><span>{error}</span></div>}

      {section === "reports" && (
        <>
          <section className="methodologist-summary">
            <div><p className="eyebrow">Шаг 1 из 2</p><h2>Отчёты по обучаемым</h2><p>Сначала выберите сотрудника.</p></div>
            <label>
              Сотрудник
              <select value={traineeId} onChange={(event) => { setTraineeId(event.target.value); setReportSessionId(""); }}>
                {trainees.map((account) => (
                  <option key={account.username} value={account.username}>{account.full_name} · {account.username}</option>
                ))}
              </select>
            </label>
            <div className="methodologist-kpis">
              <div><span>Завершено</span><strong>{completed.length}</strong></div>
              <div><span>Средний балл</span><strong>{average}</strong></div>
              <div><span>Зачтено</span><strong>{completed.filter((item) => item.assessment_report?.ready).length}</strong></div>
            </div>
          </section>

          {profile && (
            <section className="learning-profile">
              <header><div><p className="eyebrow">Шаг 2 из 2</p><h3>Что развивать дальше</h3></div><strong>{profile.overall_score}/100</strong></header>
              {!profile.sessions_completed ? (
                <div className="workflow-empty"><strong>Пока нет завершённых тренировок</strong><p>После первой тренировки здесь появятся слабые навыки и рекомендуемые сценарии.</p></div>
              ) : (
                <>
                  <div className="learning-profile__grid">
                    {profile.competencies.map((item) => (
                      <div key={item.competency}><span>{competencyLabels[item.competency] ?? item.competency}</span><strong>{item.score}</strong><small>{competencyTrendLabel(item.score, item.trend)}</small></div>
                    ))}
                  </div>
                  <h4>Рекомендуемый план</h4>
                  <ol className="recommendation-list">
                    {profile.recommendations.map((item, index) => {
                      const scenario = scenarios.find((candidate) => candidate.id === item.scenario_id);
                      return <li key={item.scenario_id}><span>{index + 1}</span><div><strong>{scenario?.title ?? item.scenario_id}</strong><small>{humanizeCompetencies(item.reasons.join("; "))}</small></div><b>Подходит на {item.score}%</b></li>;
                    })}
                  </ol>
                </>
              )}
            </section>
          )}

          <section className="methodologist-history">
            <header><div><h3>История тренировок</h3><span>Нажмите «Открыть отчёт» для подробного разбора</span></div><span>Только просмотр</span></header>
            {completed.map((session) => {
              const scenario = scenarios.find((item) => item.id === session.scenario_id);
              return (
                <article key={session.id}>
                  <div><strong>{scenario?.title ?? session.scenario_id}</strong><span>{session.scenario_id}</span></div>
                  <time>{new Date(session.created_at ?? "").toLocaleDateString("ru-RU")}</time>
                  <strong>{session.assessment_report?.total_score}</strong>
                  <span className={session.assessment_report?.ready ? "result-pass" : "result-repeat"}>{session.assessment_report?.ready ? "Зачтено" : "Повторить"}</span>
                  <Button size="small" onClick={() => setReportSessionId(session.id)}>Открыть отчёт</Button>
                </article>
              );
            })}
            {!completed.length && <div className="workflow-empty"><strong>История пока пуста</strong><p>Завершённые тренировки сотрудника появятся здесь автоматически.</p></div>}
          </section>

          {selected?.assessment_report && <SessionReport api={api} session={selected} scenario={scenarios.find((item) => item.id === selected.scenario_id)} />}
        </>
      )}

      {section === "knowledge" && (
        <section className="guided-workbench">
          <header><div><p className="eyebrow">Добавление знаний</p><h2>Научите виртуального инструктора</h2><p>Скопируйте только проверенный фрагмент документа. Загружать весь регламент сразу не нужно.</p></div><div className="workflow-counter"><strong>{approvedDocuments.length}</strong><span>материалов доступны ИИ</span></div></header>
          <div className="workflow-steps"><span className="done"><b>1</b>Добавить фрагмент</span><span><b>2</b>Независимая проверка</span><span><b>3</b>Ответы со ссылкой</span></div>
          <div className="guided-form">
            <label>Что это за документ?<select value={documentType} onChange={(event) => setDocumentType(event.target.value)}><option value="regulation">Технологический регламент</option><option value="instruction">Рабочая инструкция</option><option value="pid">Описание P&amp;ID / технологической схемы</option><option value="incident">Разбор подтверждённого инцидента</option></select><small>Тип помогает ограничить область поиска.</small></label>
            <label>Название документа<input placeholder="Например: Регламент установки ЭЛОУ-АВТ" value={documentTitle} onChange={(event) => setDocumentTitle(event.target.value)} /><small>Такое название увидит оператор в источниках ответа.</small></label>
            <label>Раздел или лист <span>необязательно</span><input placeholder="Например: раздел 7.9 или лист P&ID 10-01" value={documentSection} onChange={(event) => setDocumentSection(event.target.value)} /></label>
            <label className="guided-form__wide">Проверенный текст<textarea placeholder="Вставьте законченный фрагмент: признаки ситуации, причины, последствия и правильные действия…" value={documentText} onChange={(event) => setDocumentText(event.target.value)} /><small>{documentText.length} символов · не добавляйте пароли, персональные данные и неподтверждённые значения.</small></label>
            <div className="guided-form__action"><div><strong>После сохранения</strong><p>Материал не попадёт в ответы, пока другой специалист его не подтвердит.</p></div><Button disabled={documentTitle.trim().length < 3 || documentText.trim().length < 20} onClick={() => void createDocument()}>Отправить на проверку</Button></div>
          </div>

          <div className="review-queue">
            <header><h3>Материалы и их статус</h3><span>{documents.length} всего</span></header>
            {documents.map((document) => {
              const ownDocument = currentUsername === document.created_by;
              return <article key={document.id}><div className={`review-status ${document.approved ? "approved" : "pending"}`}>{document.approved ? "✓" : "…"}</div><div><strong>{document.title}</strong><span>{document.approved ? `Доступен ИИ · проверил ${document.approved_by}` : ownDocument ? "Ожидает проверки другого специалиста" : `Добавил ${document.created_by} · требуется ваша проверка`}</span><details><summary>Посмотреть текст</summary><p>{document.text}</p></details></div>{!document.approved && !ownDocument && <Button size="small" onClick={() => void approveDocument(document.id)}>Проверено, разрешить ИИ</Button>}</article>;
            })}
            {!documents.length && <div className="workflow-empty"><strong>Материалов пока нет</strong><p>Заполните форму выше — она подскажет минимально необходимую информацию.</p></div>}
          </div>
        </section>
      )}

      {section === "scenarios" && (
        <section className="guided-workbench">
          <header><div><p className="eyebrow">Конструктор тренировки</p><h2>Опишите ситуацию обычными словами</h2><p>ИИ предложит только черновик. Он не станет доступен инструктору без независимой проверки.</p></div></header>
          <div className="workflow-steps"><span className="done"><b>1</b>Описать ситуацию</span><span><b>2</b>Выбрать уровень</span><span><b>3</b>Проверить и опубликовать</span></div>
          <div className="guided-form">
            <label className="guided-form__wide">Что должно произойти?<textarea placeholder="Например: после снижения эффективности охлаждения давление колонны постепенно растёт, но первичный сигнал неочевиден…" value={incident} onChange={(event) => setIncident(event.target.value)} /><small>Опишите событие, признаки и чему должен научиться оператор. Не пишите готовую последовательность команд.</small></label>
            <div className="example-prompts guided-form__wide"><span>Можно начать с примера:</span>{incidentExamples.map((example) => <button key={example} onClick={() => setIncident(example)}>{example}</button>)}</div>
            <fieldset className="difficulty-picker guided-form__wide"><legend>Для какого уровня оператора?</legend>{difficultyOptions.map((item) => <button type="button" key={item.id} className={difficulty === item.id ? "active" : ""} onClick={() => setDifficulty(item.id)}><strong>{item.title}</strong><span>{item.description}</span></button>)}</fieldset>
            <label className="guided-form__wide">На основании какого материала?<select value={sourceRef} onChange={(event) => setSourceRef(event.target.value)}><option value="OilCode: утверждённый каталог сценариев">Встроенный утверждённый каталог OilCode</option>{approvedDocuments.map((document) => <option key={document.id} value={`${document.title} (${document.source_id})`}>{document.title}</option>)}</select><small>ИИ не сможет ссылаться на материал, который ещё не прошёл проверку.</small></label>
            {profile?.weak_competencies.length ? <div className="personalization-note guided-form__wide"><strong>Персонализация включена</strong><p>Черновик усилит навыки: {profile.weak_competencies.map((item) => competencyLabels[item] ?? item).join(", ")}.</p></div> : null}
            <div className="guided-form__action"><div><strong>Что получится</strong><p>События, ожидаемые действия, ошибки и критерии успеха — всё можно проверить до публикации.</p></div><Button disabled={incident.trim().length < 10} onClick={() => void createDraft()}>Создать безопасный черновик</Button></div>
          </div>

          <div className="review-queue">
            <header><h3>Черновики и опубликованные сценарии</h3><span>{drafts.length} всего</span></header>
            {drafts.map((draft) => {
              const ownDraft = currentUsername === draft.created_by;
              return <article key={draft.id}><div className={`review-status ${draft.status}`}>{draft.status === "approved" ? "✓" : draft.status === "rejected" ? "×" : "…"}</div><div><strong>{draft.content.title}</strong><span>{draftStatusLabels[draft.status]}</span><p>{draft.content.description}</p><details><summary>Проверить структуру сценария</summary><p><b>События:</b> {draft.content.disturbances.map((item) => disturbanceLabels[item.type] ?? item.type.replaceAll("_", " ")).join(" → ")}</p><ol>{draft.content.expected_actions.map((item) => <li key={item.action}><strong>{actionLabel(item.action)}:</strong> {item.rationale}</li>)}</ol><small>Способ подготовки: {draft.provider === "llm" ? "помощник ИИ" : "проверяемый резервный шаблон"}</small></details>{draft.published_scenario && <b>Код опубликованного сценария: {draft.published_scenario.id}</b>}</div>{draft.status === "review" && !ownDraft && <div className="review-actions"><Button size="small" onClick={() => void reviewDraft(draft.id, true)}>Проверено, опубликовать</Button><Button size="small" variant="danger" onClick={() => void reviewDraft(draft.id, false)}>Вернуть</Button></div>}</article>;
            })}
            {!drafts.length && <div className="workflow-empty"><strong>Черновиков пока нет</strong><p>Опишите первую учебную ситуацию в форме выше.</p></div>}
          </div>
        </section>
      )}
    </div>
  );
}
