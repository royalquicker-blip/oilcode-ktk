# Архитектура OilCode

## Контуры

| Компонент | Ответственность | Состояние | Масштабирование |
|---|---|---|---|
| Web HMI | SPA, reverse proxy, WSS | отсутствует | HPA, 2–12 |
| API | auth/RBAC, сессии, команды, realtime | Redis/PostgreSQL | HPA, 2–12 |
| Keycloak directory adapter | provisioning, realm-роли, синхронизация | PostgreSQL projection | вместе с API |
| Session Orchestrator | независимое тактирование активных сессий | Redis/PostgreSQL | replicas, 1–N |
| Simulation Engine | технологический шаг модели | отсутствует | HPA, 2–20 |
| Assessor | оценка порядка, времени, исхода | отсутствует | HPA, 2–10 |
| AI Orchestrator | типизированные задачи, schema/policy validation, fallback | отсутствует | HPA, 1–10 |
| Redis | активное состояние, Pub/Sub, tick-lock | persistent | managed/cluster |
| PostgreSQL | сессии, события, аудит | persistent | managed/HA |

## Жизненный цикл сессии

```mermaid
sequenceDiagram
    participant I as Инструктор
    participant A as API
    participant C as Session Orchestrator
    participant R as Redis
    participant S as Simulator
    participant O as Оператор
    participant E as Assessor
    participant P as PostgreSQL

    I->>A: создать и запустить сессию
    A->>R: сохранить initial state
    A->>P: записать сессию
    O->>A: WSS subscribe
    loop каждые 0,5 с
        C->>R: acquire session tick-lock с token
        C->>R: повторно прочитать актуальный state
        C->>S: state + scenario
        S-->>C: новый state + alarms
        C->>R: state + publish
        C->>R: release lock по token
        R-->>O: realtime update
    end
    O->>A: команда оператора
    A->>R: acquire тот же session lock
    A->>P: append event
    A->>A: авто-завершение по успеху, ошибке или времени
    A->>E: scenario + state + timeline
    E-->>A: score + competencies + feedback
    A->>P: финальная запись
```

## Отказоустойчивость

- API и orchestrator не владеют сессией постоянно; потеря pod не теряет state.
- Session Orchestrator не зависит от WebSocket и продолжает расчёт без браузера.
- Redis lock с проверяемым token исключает одновременный тик и команду, а также
  двойной тик при нескольких orchestrator pod.
- AI Orchestrator не меняет состояние сессии: он объясняет готовый результат
  Assessor, проверяет JSON Schema и ссылки evidence, а при ошибке gateway
  возвращает детерминированный разбор.
- Keycloak остаётся источником истины для пользователей. API использует
  отдельный service account, а локально хранит только профиль, внешний UUID и
  роли, необходимые для назначения тренировок; внешние пароли не сохраняются.
- Readiness не пропускает трафик до доступности хранилищ.
- PDB и topology spread уменьшают риск одновременной потери реплик.
- HPA использует CPU и память; requests заданы у каждого workload.
- Argo CD self-heal восстанавливает дрейф, prune удаляет выведенные ресурсы.

В production-контуре PostgreSQL и Redis разворачиваются как
StatefulSet с PVC. Для повышения требований доступности они заменяются
управляемыми или кластерными сервисами без изменения stateless-компонентов.

## Безопасность

- scrypt и HMAC JWT только для локального режима разработки; в production
  пароль передаётся напрямую в Keycloak Admin API как временный и не хранится;
- RBAC на уровне API: оператор не создаёт и не управляет сессиями;
- аудит событий с actor, role, временем и значением;
- network default deny и разрешение только необходимых потоков;
- непривилегированные контейнеры, dropped capabilities, seccomp,
  read-only root filesystem;
- secrets вынесены из manifests;
- Content Security Policy и отсутствие runtime CDN.

Для промышленной эксплуатации рекомендуется федерация с корпоративным OIDC,
ротация signing keys, mTLS/service mesh при требованиях ИБ и экспорт audit log в
SIEM.
