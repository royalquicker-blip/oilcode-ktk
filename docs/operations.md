# Эксплуатация

## Зависимости production-контура

- Kubernetes 1.29+ с metrics-server;
- ingress controller и TLS issuer/секрет;
- PostgreSQL и Redis с PVC в базовой конфигурации;
- snapshots/backup для PVC либо внешние HA PostgreSQL и Redis;
- GitLab Container Registry;
- Argo CD с доступом только к GitOps-репозиторию;
- внешний менеджер секретов.

## Наблюдение

Минимальный набор сигналов:

- readiness/liveness и число ready replicas;
- API latency/error rate и WebSocket disconnects;
- число обработанных/пропущенных тиков и lag Session Orchestrator;
- latency, provider/fallback rate и validation failures AI Orchestrator;
- ошибки Client Credentials, provisioning и длительность синхронизации Keycloak;
- HPA desired/current replicas;
- Redis memory, evictions, lock latency и replication lag;
- PostgreSQL connections, slow queries, WAL/backup age;
- частота сценарных ошибок и распределение оценок.

Приложение пишет структурируемые события в stdout, а учебные действия — в
PostgreSQL. В production stdout собирается штатным агентом кластера.

## Backup и восстановление

1. Активные сессии хранятся в Redis, завершённые и события — в PostgreSQL.
2. Для встроенного PostgreSQL настраиваются snapshots PVC; при строгом RPO/RTO
   используется внешний PostgreSQL с PITR.
3. Redis AOF и snapshots PVC уменьшают потерю активной сессии, но не заменяют
   аудит в PostgreSQL.
4. Git и registry являются источниками версии приложения; кластер можно
   пересоздать из GitOps.
5. Восстановление проверяется регулярным тестом в отдельном namespace.

## Rollback

К каждой версии привязан SHA образа. Для отката измените `newTag`
четырёх образов на предыдущий проверенный SHA и сделайте commit. Argo CD
синхронизирует предыдущее состояние. Не используйте mutable `latest`.

## Масштабирование

HPA уже настроен. Если bottleneck — расчёт, увеличивайте Simulation Engine; если
обход активных сессий — Session Orchestrator; если WebSocket и команды — API;
если массовое завершение экзаменов — Assessor.
PostgreSQL connection budget и Redis memory проверяются до увеличения верхней
границы API HPA.
