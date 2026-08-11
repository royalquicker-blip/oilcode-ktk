import { useEffect, useMemo, useState } from "react";

import { ApiClient } from "./api";
import { AdminPanel } from "./components/AdminPanel";
import { Button } from "./components/Button";
import { ChangePassword } from "./components/ChangePassword";
import { InstructorPanel } from "./components/InstructorPanel";
import { Login } from "./components/Login";
import { MaintenancePanel } from "./components/MaintenancePanel";
import { MethodologistPanel } from "./components/MethodologistPanel";
import { OperatorConsole } from "./components/OperatorConsole";
import {
  getAccessToken,
  initAuth,
  logout as logoutAuth,
  setLocalAccessToken,
  usesLocalAuth,
} from "./keycloak";
import type { Scenario, TrainingSession, User, UserAccount } from "./types";

type Workspace =
  | "operator"
  | "instructor"
  | "methodologist"
  | "auditor"
  | "maintenance"
  | "admin";

const workspaceLabels: Record<Workspace, string> = {
  operator: "Оператор",
  instructor: "Инструктор",
  methodologist: "Методолог",
  auditor: "Аудитор",
  maintenance: "Ремонтный персонал",
  admin: "Администратор",
};

export default function App() {
  const [authReady, setAuthReady] = useState(false);
  const [authenticated, setAuthenticated] = useState(false);
  const [user, setUser] = useState<User | null>(null);
  const [scenarios, setScenarios] = useState<Scenario[]>([]);
  const [sessions, setSessions] = useState<TrainingSession[]>([]);
  const [accounts, setAccounts] = useState<UserAccount[]>([]);
  const [error, setError] = useState("");
  const [showChangePassword, setShowChangePassword] = useState(false);
  const [workspace, setWorkspace] = useState<Workspace | "">(
    () => (sessionStorage.getItem("oilcode-workspace") as Workspace | null) ?? "",
  );
  const api = useMemo(() => new ApiClient(getAccessToken), []);

  useEffect(() => {
    void initAuth()
      .then((result) => setAuthenticated(result))
      .catch((reason) => {
        setError(reason instanceof Error ? reason.message : "Ошибка авторизации");
      })
      .finally(() => setAuthReady(true));
  }, []);

  useEffect(() => {
    if (!authenticated) return;
    Promise.all([api.me(), api.scenarios(), api.sessions(), api.users()])
      .then(([nextUser, nextScenarios, nextSessions, nextAccounts]) => {
        setUser(nextUser);
        setScenarios(nextScenarios);
        setSessions(nextSessions);
        setAccounts(nextAccounts);
      })
      .catch((reason) => {
        setError(reason instanceof Error ? reason.message : "Ошибка подключения");
      });
  }, [api, authenticated]);

  function acceptToken(nextToken: string) {
    setError("");
    setLocalAccessToken(nextToken);
    setAuthenticated(true);
  }

  async function logout() {
    await logoutAuth();
    setError("");
    setAuthenticated(false);
    setUser(null);
  }

  if (!authReady) return <main className="loading-screen">Авторизация…</main>;
  if (!authenticated && usesLocalAuth) return <Login onToken={acceptToken} />;
  if (!authenticated) return <main className="loading-screen">Переход к авторизации…</main>;
  if (error)
    return (
      <main className="fatal-error">
        <h1>Нет соединения с тренажёром</h1>
        <p>{error}</p>
        <Button variant="primary" onClick={logout}>Вернуться ко входу</Button>
      </main>
    );
  if (!user) return <main className="loading-screen">Загрузка…</main>;

  if (usesLocalAuth && user.must_change_password) {
    return (
      <ChangePassword
        api={api}
        mandatory
        onChanged={(accessToken) => {
          setLocalAccessToken(accessToken);
          setUser({ ...user, must_change_password: false });
        }}
      />
    );
  }

  if (showChangePassword) {
    return (
      <ChangePassword
        api={api}
        mandatory={false}
        onChanged={(accessToken) => {
          setLocalAccessToken(accessToken);
          setShowChangePassword(false);
        }}
        onCancel={() => setShowChangePassword(false)}
      />
    );
  }

  const canOperate = user.roles.some((role) =>
    ["operator", "field_operator"].includes(role),
  );
  const availableWorkspaces: Workspace[] = [];
  if (canOperate) availableWorkspaces.push("operator");
  if (user.roles.some((role) => ["instructor", "admin"].includes(role))) {
    availableWorkspaces.push("instructor");
  }
  if (user.roles.some((role) => ["methodologist", "admin"].includes(role))) {
    availableWorkspaces.push("methodologist");
  }
  if (user.roles.includes("auditor")) availableWorkspaces.push("auditor");
  if (user.roles.includes("maintenance")) availableWorkspaces.push("maintenance");
  if (user.roles.includes("admin")) availableWorkspaces.push("admin");
  const selectedWorkspace: Workspace | "" = availableWorkspaces.includes(workspace as Workspace)
    ? (workspace as Workspace)
    : availableWorkspaces.length === 1
      ? availableWorkspaces[0]
      : "";

  function chooseWorkspace(next: Workspace) {
    sessionStorage.setItem("oilcode-workspace", next);
    setWorkspace(next);
  }

  if (!selectedWorkspace) {
    return (
      <main className="role-choice">
        <section>
          <p className="eyebrow">Рабочее место</p>
          <h1>Выберите режим работы</h1>
          <p>{user.username}</p>
          <div>
            {availableWorkspaces.map((item, index) => (
              <Button
                key={item}
                variant={index === 0 ? "primary" : "secondary"}
                onClick={() => chooseWorkspace(item)}
              >
                {workspaceLabels[item]}
              </Button>
            ))}
          </div>
          <Button variant="ghost" onClick={() => void logout()}>Выйти</Button>
        </section>
      </main>
    );
  }

  return (
    <main className="app-shell">
      <header className="topbar">
        <div className="topbar__brand">
          <div className="brand-mark brand-mark--small">КТК</div>
          <div>
            <strong>ЭЛОУ-АВТ · КТК</strong>
            <span>Цифровой операторный тренажёр</span>
          </div>
        </div>
        <nav className="topbar__workspaces" aria-label="Режим работы">
          {availableWorkspaces.map((item) => (
            <Button
              key={item}
              variant="ghost"
              size="small"
              className={item === selectedWorkspace ? "is-active" : ""}
              aria-current={item === selectedWorkspace ? "page" : undefined}
              onClick={() => chooseWorkspace(item)}
            >
              {workspaceLabels[item]}
            </Button>
          ))}
        </nav>
        <div className="topbar__meta">
          <span className="system-online">Данные загружены</span>
          <span className="ai-system">ИИ проверяется при запросе</span>
          <span className="topbar__user">{user.full_name || user.username}</span>
          {usesLocalAuth && (
            <Button
              variant="ghost"
              size="small"
              onClick={() => setShowChangePassword(true)}
            >
              Сменить пароль
            </Button>
          )}
          <Button variant="ghost" size="small" onClick={() => void logout()}>
            Выйти
          </Button>
        </div>
      </header>
      {selectedWorkspace === "admin" ? (
        <AdminPanel
          api={api}
          accounts={accounts}
          onCreated={(account) => setAccounts((current) => [...current, account])}
          onSynced={setAccounts}
        />
      ) : selectedWorkspace === "maintenance" ? (
        <MaintenancePanel scenarios={scenarios} />
      ) : selectedWorkspace === "methodologist" || selectedWorkspace === "auditor" ? (
        <MethodologistPanel
          api={api}
          accounts={accounts}
          scenarios={scenarios}
          initialSessions={sessions}
          currentUsername={user.username}
          readOnly={selectedWorkspace === "auditor"}
        />
      ) : selectedWorkspace === "instructor" ? (
        <InstructorPanel
          api={api}
          accounts={accounts}
          scenarios={scenarios}
          initialSessions={sessions}
        />
      ) : (
        <OperatorConsole
          api={api}
          scenarios={scenarios}
          initialSessions={sessions.filter(
            (session) => session.trainee_id === user.username,
          )}
        />
      )}
    </main>
  );
}
