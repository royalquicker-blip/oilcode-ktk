import { type FormEvent, useState } from "react";

import { login } from "../api";
import { Button } from "./Button";

export function Login({ onToken }: { onToken: (token: string) => void }) {
  const [username, setUsername] = useState("operator");
  const [password, setPassword] = useState("operator123");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    setLoading(true);
    setError("");
    try {
      onToken(await login(username, password));
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Ошибка входа");
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="login-shell">
      <section className="login-hero">
        <div className="brand-mark">КТК</div>
        <p className="eyebrow">КТК · цифровой тренажёр</p>
        <h1>Тренажёр ЭЛОУ-АВТ</h1>
        <p>
          Подготовка операторов электрообессоливающей и атмосферно-вакуумной
          установки: динамическая модель, аварийные сценарии и проверяемый
          ИИ-разбор решений.
        </p>
        <div className="login-capabilities" aria-label="Возможности тренажёра">
          <span><strong>0,5 с</strong> шаг модели</span>
          <span><strong>15</strong> сценариев</span>
          <span><strong>ИИ</strong> разбор ошибок</span>
        </div>
      </section>
      <form className="login-card" onSubmit={submit}>
        <div>
          <p className="eyebrow">Авторизация</p>
          <h2>Вход в рабочее место</h2>
        </div>
        <label>
          Пользователь
          <input
            value={username}
            onChange={(event) => setUsername(event.target.value)}
            autoComplete="username"
          />
        </label>
        <label>
          Пароль
          <input
            type="password"
            value={password}
            onChange={(event) => setPassword(event.target.value)}
            autoComplete="current-password"
          />
        </label>
        {error && <p className="form-error">{error}</p>}
        <Button variant="primary" type="submit" disabled={loading}>
          {loading ? "Подключение…" : "Войти"}
        </Button>
        <p className="form-hint">
          Роль определяет доступные экраны и команды. Все действия
          журналируются.
        </p>
      </form>
    </main>
  );
}
