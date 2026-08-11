import { useState } from "react";

import type { ApiClient } from "../api";
import type { Role, UserAccount } from "../types";
import { Button } from "./Button";

interface Props {
  api: ApiClient;
  accounts: UserAccount[];
  onCreated: (account: UserAccount) => void;
  onSynced: (accounts: UserAccount[]) => void;
}

const assignableRoles: Array<{ value: Role; label: string }> = [
  { value: "operator", label: "Оператор" },
  { value: "field_operator", label: "Полевой оператор" },
  { value: "instructor", label: "Инструктор" },
  { value: "methodologist", label: "Методолог" },
  { value: "auditor", label: "Аудитор" },
  { value: "maintenance", label: "Ремонтный персонал" },
  { value: "admin", label: "Администратор" },
];

const roleLabels = Object.fromEntries(
  assignableRoles.map((item) => [item.value, item.label]),
) as Record<Role, string>;

const roleDescriptions: Record<Role, string> = {
  operator: "Проходит тренировки и контрольные испытания",
  field_operator: "Отрабатывает действия на площадке",
  instructor: "Назначает испытания и следит за сессиями",
  methodologist: "Смотрит отчёты и готовит учебные материалы",
  auditor: "Просматривает результаты и журнал действий",
  maintenance: "Работает со сценариями ремонта оборудования",
  admin: "Создаёт пользователей и управляет доступом",
};

export function AdminPanel({ api, accounts, onCreated, onSynced }: Props) {
  const [username, setUsername] = useState("");
  const [fullName, setFullName] = useState("");
  const [password, setPassword] = useState("");
  const [roles, setRoles] = useState<Role[]>(["operator"]);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [notice, setNotice] = useState("");
  const [syncing, setSyncing] = useState(false);

  function toggleRole(role: Role) {
    setRoles((current) =>
      current.includes(role)
        ? current.filter((item) => item !== role)
        : [...current, role],
    );
  }

  async function create() {
    setSaving(true);
    setError("");
    setNotice("");
    try {
      const account = await api.createUser({
        username,
        full_name: fullName,
        password,
        roles,
      });
      onCreated(account);
      setUsername("");
      setFullName("");
      setPassword("");
      setRoles(["operator"]);
      setNotice(
        account.identity_provider === "keycloak"
          ? `Пользователь ${account.full_name} создан в Keycloak.`
          : `Пользователь ${account.full_name} создан.`,
      );
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Не удалось создать пользователя");
    } finally {
      setSaving(false);
    }
  }

  async function syncDirectory() {
    setSyncing(true);
    setError("");
    setNotice("");
    try {
      const nextAccounts = await api.syncUsers();
      onSynced(nextAccounts);
      setNotice(`Реестр обновлён: ${nextAccounts.length} пользователей.`);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Не удалось обновить реестр");
    } finally {
      setSyncing(false);
    }
  }

  return (
    <div className="admin-layout">
      <section className="admin-create-card">
        <p className="eyebrow">Управление доступом</p>
        <h2>Добавить сотрудника</h2>
        <p className="admin-create-card__intro">
          Заполните данные сверху вниз. При подключённом Keycloak учётная запись будет создана и в нём; локально — в учебном реестре.
        </p>
        <div className="workflow-steps workflow-steps--compact">
          <span className="done"><b>1</b>Данные сотрудника</span>
          <span><b>2</b>Права доступа</span>
          <span><b>3</b>Передать временный пароль</span>
        </div>
        <label>
          Фамилия, имя, отчество
          <input
            value={fullName}
            autoComplete="off"
            onChange={(event) => setFullName(event.target.value)}
            placeholder="Иванов Иван Иванович"
          />
        </label>
        <label>
          Логин
          <input
            value={username}
            autoComplete="off"
            onChange={(event) => setUsername(event.target.value)}
            placeholder="operator.ivanov"
          />
        </label>
        <label>
          Временный пароль
          <input
            type="password"
            value={password}
            autoComplete="new-password"
            onChange={(event) => setPassword(event.target.value)}
            placeholder="Не менее 8 симв., буквы разного регистра + цифры/символы"
          />
        </label>
        <p className="admin-create-card__intro">
          При создании учётной записи пароль помечается как временный —
          сотрудник обязан сменить его при первом входе.
        </p>
        <fieldset className="role-picker">
          <legend>Какие права нужны?</legend>
          <p>Обычно достаточно одной роли. Несколько выбирайте только если сотрудник совмещает обязанности.</p>
          {assignableRoles.map((role) => (
            <label key={role.value}>
              <input
                type="checkbox"
                checked={roles.includes(role.value)}
                onChange={() => toggleRole(role.value)}
              />
              <span><strong>{role.label}</strong><small>{roleDescriptions[role.value]}</small></span>
            </label>
          ))}
        </fieldset>
        {error && <p className="form-error">{error}</p>}
        {notice && <p className="form-success">{notice}</p>}
        <Button
          variant="primary"
          disabled={saving || !username || !fullName || password.length < 8 || !roles.length}
          onClick={() => void create()}
        >
          {saving ? "Создание…" : "Создать сотрудника"}
        </Button>
      </section>

      <section className="user-directory-card">
        <header>
          <div>
            <p className="eyebrow">Персонал КТК</p>
            <h2>Пользователи системы</h2>
          </div>
          <div className="directory-actions">
            <strong>{accounts.length}</strong>
            <Button
              variant="secondary"
              size="small"
              disabled={syncing}
              onClick={() => void syncDirectory()}
            >
              {syncing ? "Синхронизация…" : "Обновить реестр"}
            </Button>
          </div>
        </header>
        <div className="user-directory">
          {accounts.map((account) => (
            <article key={account.username}>
              <div className="user-avatar">
                {account.full_name
                  .split(/\s+/)
                  .slice(0, 2)
                  .map((part) => part[0])
                  .join("")}
              </div>
              <div>
                <strong>{account.full_name}</strong>
                <span>{account.username}</span>
              </div>
              <div className="user-roles">
                {account.roles.map((role) => (
                  <span key={role}>{roleLabels[role]}</span>
                ))}
              </div>
              <span className="identity-provider">
                {account.identity_provider === "keycloak" ? "KEYCLOAK" : "LOCAL"}
              </span>
              <span className={account.active ? "user-active" : "user-inactive"}>
                {account.active ? "Активен" : "Отключён"}
              </span>
              {account.must_change_password && (
                <span className="identity-provider">ТРЕБУЕТСЯ СМЕНА ПАРОЛЯ</span>
              )}
            </article>
          ))}
        </div>
      </section>
    </div>
  );
}
