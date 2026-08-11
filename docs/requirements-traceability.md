# Матрица соответствия требованиям

Матрица связывает требования исходного кейса с реализацией и проверкой. Статус
«реализовано» означает программное соответствие прототипа; технологическая
аттестация отдельно требует эксперта установки.

| Требование материалов | Реализация | Проверка | Статус |
|---|---|---|---|
| ФТ-01, ФТ-08, ФТ-09: ЭЛОУ и качество | MiFi-баланс воды/солей, вода, деэмульгатор, напряжение | `test_simulation.py` | Реализовано |
| ФТ-04, ФТ-24: насосы и резерв | рабочий/резервный насос, потеря подачи | scenario/API tests | Реализовано |
| ФТ-30: печь и безопасный останов | fuel, trip, температура, ESD | simulation/assessment tests | Реализовано |
| ФТ-50: штатные операции | NRM-01…NRM-05 | `test_scenarios.py` | 5 сценариев |
| ФТ-51 и аварийные сценарии | EMR-01…EMR-10 | `test_scenarios.py` | 10 сценариев |
| Не менее трёх одновременных сессий | UUID isolation, Redis state/lock/pubsub | `test_role_separation_and_three_isolated_sessions` | Реализовано |
| Отклик интерфейса не более 1 с | tick 0,5 с, WebSocket push | config + realtime integration | Архитектурно обеспечено |
| Разделение ролей | 6 ролей, route guards | API 403 test | Реализовано |
| Журнал и разбор действий | PostgreSQL event log, assessment report | command/assessment flow test | Реализовано |
| Объективная оценка компетенций | время, порядок, отклонения, восстановление, потери, энергия, риск | `test_assessment.py`, `test_analytics.py` | Реализовано программно |
| Адаптивное обучение | исторический профиль, тренд навыков, ranked plan | `test_learning_profile_prioritizes_weak_competency` | Реализовано программно |
| RAG AI-инструктор | approved knowledge, state/timeline context, evidence allowlist | AI/API tests | Реализовано программно |
| Генерация сценариев | LLM draft, DSL allowlist, independent review, публикация | `test_ai_scenario_draft_requires_independent_review_before_publication` | Реализовано программно |
| Экономичный режим | constrained MiFi grid optimizer, выход/качество/стоимость | `test_optimizer_returns_safe_calibratable_mode_for_variable_feedstock` | Требует калибровки |
| Изменяющееся сырьё | плотность, вода, соль, сера, light fraction | API/simulation tests | Реализовано программно |
| Predictive early warning | historian window, trend, horizon, time-to-limit, probability | `test_early_warning_predicts_limit_crossing_before_alarm` | Базовая модель; требует данных |
| Модульность и замена модели | HTTP contracts API–sim–assessor | service unit tests | Реализовано |
| Windows и Linux | browser client + OCI server runtime | web build / containers | Реализовано |
| Масштабирование | stateless services, HPA, Redis lock | Kustomize validation | Реализовано |
| Отказоустойчивое развёртывание | probes, PDB, spread, Argo self-heal | manifest render | Реализовано |
| CI/CD | lint, tests, Docker build, scan, SHA promotion | GitLab pipeline config | Реализовано |
| Защита контура | non-root, seccomp, NetworkPolicy, CSP, secrets | manifests/config | Реализовано |

## Что требует приёмки на реальном стенде

1. Нагрузочный прогон при целевом числе операторов и подтверждение p95 UI ≤ 1 с.
2. Экспертная валидация коэффициентов MiFi, таймингов и критериев готовности.
3. Учения по потере pod/node, Redis failover и восстановлению PostgreSQL.
4. Интеграция с корпоративными OIDC, registry, ingress, PKI, SIEM и backup.
5. UX-приёмка операторами на целевых мониторах и утверждение HMI-стандарта.
