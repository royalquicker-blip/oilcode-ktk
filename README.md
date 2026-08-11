# OilCode КТК — масштабируемый тренажёрный комплекс

Масштабируемый браузерный тренажёр с рабочими местами оператора и инструктора,
отдельными сервисами моделирования и оценивания, централизованным состоянием
сессий в Redis, историей и аудитом в PostgreSQL, контейнерными сборками,
Kubernetes, GitLab CI и GitOps-развёртыванием через Argo CD.

## Что реализовано

- 5 штатных и 10 аварийных сценариев ЭЛОУ-АВТ, собранных на основе материалов
  кейса;
- динамическая MiFi-модель с шагом 0,5 с, возмущениями, тревогами и командами;
- независимые параллельные учебные сессии и передача состояния через WebSocket;
- фоновое тактирование активных сессий независимо от открытого браузера;
- тренировочный режим с алгоритмом, следующей подсказкой и разбором команды;
- боевой режим без раскрытия последовательности действий;
- автоматическое завершение по успеху, критическому действию или тайм-ауту с
  сохранением вывода для оператора и полного отчёта для инструктора;
- вход через Keycloak и разделение рабочих мест по ролям оператора, полевого
  оператора, инструктора, методолога, администратора и аудитора;
- локальный реестр персонала: администратор создаёт учётные записи, а инструктор
  назначает сценарий конкретному оператору из списка;
- provisioning через Keycloak Admin API: временный пароль, realm-роли и
  синхронизируемая локальная проекция без хранения внешних паролей;
- рабочее место методолога с персональной историей и отчётами только для чтения;
- журнал команд, хронология сессии, причинно-последовательная оценка и адаптивная
  рекомендация следующего сценария;
- безопасный ИИ-разбор ошибок через отдельный AI Orchestrator, JSON Schema,
  evidence allowlist и детерминированный fallback;
- краткая методическая карта каждой задачи: цель, последовательность действий,
  объяснение способа выполнения, сроки и критерии успеха;
- сохраняемый отчёт инструктора с ошибками, пропусками, хронологией,
  компетенциями и рекомендацией следующего сценария;
- операторская HMI и инструкторская панель;
- health/readiness probes, HPA, PDB, NetworkPolicy и hardened security context;
- pipeline качества, тестов, сборки четырёх OCI-образов, Trivy-проверки и
  продвижения immutable SHA-тегов в GitOps-репозиторий;
- автоматическая GitOps-доставка production-окружения через Argo CD.

Подробная трассировка источников и границы прототипной адаптации приведены в
[описании происхождения сценариев](docs/scenario-provenance.md).

## Архитектура

```mermaid
flowchart LR
    U["Оператор / инструктор"] -->|HTTPS / WSS| W["Web HMI · nginx"]
    W --> A["API · auth, роли, сессии"]
    A --> O["Session Orchestrator"]
    O --> S["Simulation Engine · MiFi"]
    A --> S
    A --> E["Assessor · causal/sequence"]
    A --> AI["AI Orchestrator · explanations"]
    AI -.-> L["OpenAI-compatible LLM Gateway"]
    A <--> R[("Redis · state, pub/sub, locks")]
    A --> P[("PostgreSQL · sessions, events, audit")]
    G["GitLab CI · test/build/scan"] --> CR[("Container Registry")]
    G --> GR[("GitOps repository")]
    GR --> AR["Argo CD Application"]
    AR --> K["Kubernetes · production"]
    CR --> K
```

API принимает команды и доставляет состояние подписчикам через Redis Pub/Sub.
Отдельный Session Orchestrator тактирует активные сессии даже при отсутствии
WebSocket-подключений. Команды и тики используют общий Redis-lock с уникальным
token, поэтому несколько экземпляров не обрабатывают один снимок одновременно.
API, orchestrator, Simulation Engine и Assessor не хранят локального состояния и
масштабируются независимо. Orchestrator запускается из того же OCI-образа, что и
API, с отдельным `APP_MODULE`, поэтому набор из четырёх публикуемых образов не
изменился.

ИИ-контур по умолчанию работает в проверяемом fallback-режиме. Для подключения
локального LiteLLM/vLLM/OpenAI-совместимого gateway задайте `LLM_GATEWAY_URL` и,
при необходимости, `LLM_API_KEY` и `LLM_MODEL_ALIAS`. Модель объясняет только
ошибки детерминированного оценщика и не имеет инструментов управления установкой.

## Быстрый запуск

Требуются Docker Engine с Compose v2:

```bash
docker compose up --build -d
docker compose ps
```

Интерфейс: <http://localhost:8080>

Учебные учётные записи:

| Роль | Логин | Пароль |
|---|---|---|
| Оператор | `operator` | `operator123` |
| Инструктор | `instructor` | `instructor123` |
| Методолог | `methodologist` | `methodologist123` |
| Администратор | `admin` | `admin123` |
| Аудитор | `auditor` | `auditor123` |

Эти пароли предназначены только для локальной разработки. В локальном режиме
администратор создаёт пользователей прямо в АРМ. При подключении Keycloak
Keycloak становится источником истины: OilCode создаёт пользователя через
service account, назначает роли и хранит только профиль/внешний UUID. Настройка
описана в [инструкции Keycloak](docs/keycloak.md). Если provisioning service
account ещё не настроен, существующие пользователи могут входить, но создание и
синхронизация персонала временно недоступны. Остановка:

```bash
docker compose down
```

## Локальная разработка и тесты

```bash
make install
make check
```

Отдельные команды:

```bash
./.venv/bin/pytest backend
./.venv/bin/ruff check backend
./.venv/bin/ruff format --check backend
corepack pnpm --dir web lint
corepack pnpm --dir web test -- --run
corepack pnpm --dir web build
```

OpenAPI API Gateway доступен по `/api/docs` при запуске через web-контейнер.

## Kubernetes

Kubernetes-манифесты хранятся только в каталоге `k8s` отдельного проекта
`oilcode/oilcode-gitops`. Argo CD настраивается через UI на этот каталог;
копии манифестов в репозитории приложения намеренно нет.

Секреты в Git не хранятся. До первого sync в namespace `oilcode` создаётся
только `oilcode-runtime` с подключениями PostgreSQL и Redis. Узлы Kubernetes
скачивают образы из настроенного Container Registry. При необходимости доступ
к приватному registry задаётся через `imagePullSecret`. DNS и TLS для Ingress
настраиваются под домен целевого окружения.
Рекомендуемый источник runtime-секретов — External Secrets, Vault либо менеджер
секретов платформы. Пользователи и роли хранятся в Keycloak; отдельные JWT-ключи
и список пользователей в Kubernetes не нужны. Настройка realm и клиентов описана
в [инструкции Keycloak](docs/keycloak.md).

## GitLab CI и Argo CD

Pipeline в `.gitlab-ci.yml`:

1. проверяет Python/TypeScript и форматирование;
2. выполняет backend и frontend тесты;
3. Docker runner собирает `api`, `sim-engine`, `assessor`, `web`;
4. публикует образы с тегом `$CI_COMMIT_SHA`;
5. сканирует образы Trivy;
6. автоматически записывает SHA-теги в `k8s/kustomization.yaml`
   GitOps-репозитория, который читает Argo CD.

CI/CD variables для GitLab (`Settings → CI/CD → Variables`):

| Переменная | Назначение |
|---|---|
| `REGISTRY` | Адрес registry без `https://`, например `registry.example.com`; путь проекта добавляется автоматически из `CI_PROJECT_PATH` |
| `REGISTRY_USERNAME` | Имя пользователя deploy token проекта `oilcode-ktk` |
| `REGISTRY_PASSWORD` | Deploy token со scopes `read_registry`, `write_registry` |
| `GITOPS_TOKEN` | Project access token проекта `oilcode-gitops` с ролью Maintainer и единственным scope `write_repository` (для push в protected `master`) |

Секретные `REGISTRY_PASSWORD` и `GITOPS_TOKEN` должны быть Masked и
Protected. Ветка `master` также должна быть protected. Адрес GitOps-репозитория
уже задан в pipeline, а токен передаётся через временный credential helper и не
сохраняется в Git remote. Если встроенный GitLab Container Registry настроен,
переменные registry автоматически наследуют стандартные `CI_REGISTRY*`; явные значения
нужны только когда эти встроенные переменные пусты. Токены хранятся только в
настройках CI/CD и получают минимально необходимые права. Ветка доставки —
`master`.

Сборка использует системный Docker daemon runner'а. Для приватного registry с
собственным центром сертификации CA настраивается на runner'е; проверка TLS не
отключается.

Bootstrap Argo CD описан в README репозитория `oilcode-gitops`. После успешного
pipeline commit в GitOps выполняется автоматически и сериализуется через
`resource_group`; Argo CD применяет изменение с auto-sync, self-heal и prune.

## Эксплуатационные границы

MiFi-модель пригодна для обучения логике действий и интеграционного прототипа,
но перед аттестационным применением её коэффициенты, сценарные времена,
success-conditions и критические действия должны пройти HAZOP/экспертную
валидацию технологами конкретной установки. Подключение реальной АСУ ТП
намеренно отсутствует: стенд не выдаёт управляющие воздействия в производство.

Подробности:

- [архитектура](docs/architecture.md);
- [настройка Keycloak](docs/keycloak.md);
- [матрица соответствия требованиям](docs/requirements-traceability.md);
- [эксплуатация и восстановление](docs/operations.md);
- [подключение ИИ и границы безопасности](docs/ai-integration.md).
