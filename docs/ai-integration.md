# Подключение ИИ в OilCode

## Реализованный контур

Первая задача AI Orchestrator — `explain_operator_error@1`. API формирует
структурированный запрос только после завершения детерминированной оценки и
передаёт в ИИ-контур:

- обнаруженные Assessor ошибки и его версию;
- обезличенную временную шкалу действий без `actor_id`;
- ожидаемые действия и rationale утверждённого сценария;
- идентификатор и источник сценария;
- версию MiFi-модели.

LLM не получает токены управления, произвольные tools, прямой доступ к Redis,
PostgreSQL или симулятору. Итоговый балл модель не рассчитывает и не меняет.

## Подключение gateway

По умолчанию `LLM_GATEWAY_URL` пуст: интерфейс возвращает объяснимый
детерминированный fallback и остаётся работоспособным без сети и модели.

Для OpenAI-совместимого LiteLLM, vLLM или другого внутреннего gateway:

```bash
export LLM_GATEWAY_URL=http://llm-gateway.internal:4000
export LLM_MODEL_ALIAS=explanation-small
export LLM_API_KEY=internal-token-if-required
docker compose up --build -d
```

Если URL заканчивается на `/v1`, клиент вызывает `/v1/chat/completions` без
дублирования префикса. Запрос использует `temperature=0` и
`response_format.type=json_schema`.

### OpenAI-compatible endpoint

Пример конфигурации OpenAI-совместимого endpoint:

```text
LLM_GATEWAY_URL=https://api.openai.com/v1
LLM_MODEL_ALIAS=gpt-4o-mini
LLM_TIMEOUT_S=30
```

Ключ хранится только в Kubernetes Secret `oilcode-llm`. Модель можно заменить
на Qwen или внутренний vLLM без изменения API OilCode. Клиент сначала запрашивает
строгий `json_schema`; если конкретный provider его не поддерживает, выполняется
одна попытка `json_object` с той же схемой в prompt. Результат в любом случае
проходит Pydantic-валидацию и evidence allowlist, иначе используется
детерминированный fallback.

Перед сменой provider или модели нужно повторно прогнать набор eval и
проверить поддержку строгой выходной схемы.

## Проверки и fallback

Ответ LLM принимается только когда одновременно выполнены условия:

1. JSON соответствует `AIExplanationContent`;
2. заполнены summary, последствия, правильная последовательность и evidence;
3. confidence находится в диапазоне 0–1;
4. каждый `source_id` присутствует во входном evidence catalog.

Сетевая ошибка, timeout, невалидный JSON, нарушение schema или ссылка на
неразрешённый источник включают deterministic fallback. Каждый запрос и итоговый
ответ сохраняются append-only в таблице `ai_interactions` с request ID, provider,
model alias и policy version.

## Пользовательский вызов

После формирования итогового отчёта оператор или инструктор нажимает
«Сформировать ИИ-разбор». Внутренний API-вызов:

```text
POST /v1/sessions/{session_id}/ai/explanation
```

Для незавершённой сессии или отчёта без обнаруженных ошибок возвращается `409`.
