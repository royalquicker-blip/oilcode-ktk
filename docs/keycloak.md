# Настройка Keycloak для OilCode

В промышленном развёртывании Keycloak является источником истины для
пользователей. Браузер использует Authorization Code Flow с PKCE, API проверяет
подписанный access token по JWKS, а отдельный конфиденциальный service account
используется только backend-сервисом для provisioning и синхронизации каталога.
Пароли Keycloak в OilCode не сохраняются.

## 1. Realm и роли

Создайте realm `oilcode` либо используйте другой realm, изменив
`KEYCLOAK_REALM` во frontend ConfigMap и `KEYCLOAK_ISSUER` в backend ConfigMap.
В realm создайте роли:

- `operator` — рабочее место оператора и самостоятельные тренировки;
- `field_operator` — те же операторские возможности;
- `instructor` — назначение боевых испытаний, мониторинг и отчёты;
- `methodologist` — персональные отчёты и статистика без назначения сценариев;
- `admin` — инструкторские возможности и администрирование;
- `auditor` — просмотр сессий и отчётов без изменения данных;
- `maintenance` — ремонтный персонал.

Отключите изменение username: он используется как стабильный человекочитаемый
идентификатор в учебных сессиях, а внешний Keycloak UUID хранится отдельно.

Provisioning из АРМ администратора назначает именно realm-роли. API при проверке
токена также принимает совместимые client roles клиента `oilcode-api`. Если
пользователю назначено несколько OilCode-ролей, после входа он может выбрать и
переключать доступные рабочие места.

## 2. Клиент браузера

Создайте публичный OpenID Connect client `oilcode-web`:

- Client authentication: `Off`;
- Standard flow: `On`;
- Direct access grants: `Off`;
- Valid redirect URIs: `https://oilcode.example.com/*`;
- Valid post logout redirect URIs: `https://oilcode.example.com/*`;
- Web origins: `https://oilcode.example.com`;
- Proof Key for Code Exchange Code Challenge Method: `S256`.

## 3. Service account для provisioning

Создайте отдельный OIDC client `oilcode-user-provisioner`:

- Client authentication: `On`;
- Service accounts roles: `On`;
- Standard flow и Direct access grants: `Off`;
- секрет хранится только в Secret/Vault и передаётся контейнеру API;
- service account получает минимальные client roles клиента `realm-management`:
  `manage-users`, `view-users`, `query-users`, `view-realm`.

Backend получает service token через Client Credentials Grant, создаёт
пользователя вызовом Admin REST API, задаёт временный пароль с обязательным
`UPDATE_PASSWORD` и назначает выбранные realm-роли. Если назначение ролей или
локальная запись не удались, созданный пользователь удаляется компенсирующим
запросом.

Переменные API:

```text
AUTH_MODE=keycloak
KEYCLOAK_ISSUER=https://keycloak.example.com/realms/oilcode
KEYCLOAK_AUDIENCE=oilcode-api
KEYCLOAK_ROLES_CLIENT_ID=oilcode-api
KEYCLOAK_ADMIN_CLIENT_ID=oilcode-user-provisioner
KEYCLOAK_ADMIN_CLIENT_SECRET=<из Secret/Vault>
```

`KEYCLOAK_ADMIN_URL` и `KEYCLOAK_ADMIN_REALM` необязательны: по умолчанию они
выводятся из `KEYCLOAK_ISSUER`. Явные значения нужны, если внутренний адрес
Admin API отличается от публичного issuer. Для внутреннего CA используйте
`KEYCLOAK_CA_FILE`; отключать TLS-проверку в production нельзя.

Provisioning client не является условием запуска API. Без
`KEYCLOAK_ADMIN_CLIENT_SECRET` существующие пользователи продолжают входить и
работать в пределах своих ролей, а собственный профиль формируется из access
token. Операции создания и принудительной синхронизации пользователей в этом
режиме возвращают `503` до настройки service account.

## 4. Аудитория API

Создайте client `oilcode-api` без браузерных flow. Добавьте audience mapper,
который включает `oilcode-api` в поле `aud` access token клиента `oilcode-web`.
API отклоняет токены с другой аудиторией.

Роли могут приходить как realm roles (`realm_access.roles`) либо как client
roles клиента `oilcode-api` (`resource_access.oilcode-api.roles`).

## 5. Синхронизация каталога

При открытии списка персонала инструктором, методологом, аудитором или
администратором OilCode читает пользователей и effective realm-роли из
Keycloak. В PostgreSQL сохраняется проекция: `username`, отображаемое имя,
Keycloak UUID, роли и признак активности. Пароль и credential metadata не
копируются. Пользователи, исчезнувшие из Keycloak, помечаются неактивными; это
не затрагивает локальные dev-учётные записи.

Администратор может принудительно обновить проекцию кнопкой «Обновить реестр»
или вызовом `POST /v1/users/sync`. При недоступности Keycloak API возвращает
`503`, чтобы инструктор не назначил сценарий по заведомо устаревшему каталогу.

## 6. Проверка

Назначьте тестовому пользователю роль `operator`, откройте
`https://oilcode.example.com` и убедитесь, что он сразу попадает в рабочее место
оператора. Для пользователя с ролью `instructor` должен открыться экран
назначения и мониторинга испытаний. Пользователь без перечисленных ролей получит
ответ `403` от API.

Затем войдите как администратор OilCode, создайте тестового оператора и проверьте
в Keycloak Admin Console: пользователь создан, временный пароль требует смены,
а realm-role `operator` назначена. Нажмите «Обновить реестр» и убедитесь, что
пользователь доступен инструктору.

Адрес realm и клиентов задаётся без пересборки frontend в `k8s/web-config.js`
GitOps-репозитория. Если Keycloak использует частный CA, он добавляется в
целевом окружении; проверку TLS отключать нельзя.

Контракты основаны на официальных документах:
[Keycloak Admin REST API](https://www.keycloak.org/docs-api/latest/rest-api/index.html)
и [Server Administration Guide](https://www.keycloak.org/docs/latest/server_admin/).
