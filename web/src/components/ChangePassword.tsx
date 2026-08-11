import { type FormEvent, useState } from "react";

import type { ApiClient } from "../api";
import { Button } from "./Button";

export function ChangePassword({
  api,
  mandatory,
  onChanged,
  onCancel,
}: {
  api: ApiClient;
  mandatory: boolean;
  onChanged: (accessToken: string) => void;
  onCancel?: () => void;
}) {
  const [currentPassword, setCurrentPassword] = useState("");
  const [newPassword, setNewPassword] = useState("");
  const [confirmPassword, setConfirmPassword] = useState("");
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(false);

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (newPassword !== confirmPassword) {
      setError("Новый пароль и подтверждение не совпадают");
      return;
    }
    setLoading(true);
    setError("");
    try {
      const result = await api.changePassword(currentPassword, newPassword);
      onChanged(result.access_token);
    } catch (reason) {
      setError(reason instanceof Error ? reason.message : "Не удалось сменить пароль");
    } finally {
      setLoading(false);
    }
  }

  return (
    <main className="login-shell">
      <section className="login-hero">
        <div className="brand-mark">КТК</div>
        <p className="eyebrow">Безопасность учётной записи</p>
        <h1>Смена пароля</h1>
        <p>
          Пароль должен содержать не менее 8 символов и сочетать минимум три
          из четырёх групп: строчные буквы, заглавные буквы, цифры,
          спецсимволы. Пароль не должен содержать логин.
        </p>
      </section>
      <form className="login-card" onSubmit={submit}>
        <div>
          <p className="eyebrow">{mandatory ? "Требуется действие" : "Профиль"}</p>
          <h2>{mandatory ? "Установите новый пароль" : "Смена пароля"}</h2>
        </div>
        {mandatory && (
          <p className="form-hint">
            Учётная запись создана с временным паролем. Продолжить работу
            можно только после установки собственного пароля.
          </p>
        )}
        <label>
          Текущий пароль
          <input
            type="password"
            value={currentPassword}
            onChange={(event) => setCurrentPassword(event.target.value)}
            autoComplete="current-password"
          />
        </label>
        <label>
          Новый пароль
          <input
            type="password"
            value={newPassword}
            onChange={(event) => setNewPassword(event.target.value)}
            autoComplete="new-password"
          />
        </label>
        <label>
          Повторите новый пароль
          <input
            type="password"
            value={confirmPassword}
            onChange={(event) => setConfirmPassword(event.target.value)}
            autoComplete="new-password"
          />
        </label>
        {error && <p className="form-error">{error}</p>}
        <Button variant="primary" type="submit" disabled={loading}>
          {loading ? "Сохранение…" : "Сменить пароль"}
        </Button>
        {!mandatory && onCancel && (
          <Button variant="ghost" type="button" onClick={onCancel}>
            Отмена
          </Button>
        )}
      </form>
    </main>
  );
}
