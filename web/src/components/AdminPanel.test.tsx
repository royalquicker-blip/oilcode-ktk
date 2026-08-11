import { fireEvent, render, screen, waitFor } from "@testing-library/react";
import { vi } from "vitest";

import type { ApiClient } from "../api";
import type { UserAccount } from "../types";
import { AdminPanel } from "./AdminPanel";

test("admin creates an operator account", async () => {
  const account: UserAccount = {
    username: "operator.ivanov",
    full_name: "Иванов Иван Иванович",
    roles: ["operator"],
    active: true,
    identity_provider: "local",
    created_at: "2026-08-10T12:00:00Z",
    must_change_password: true,
  };
  const createUser = vi.fn().mockResolvedValue(account);
  const onCreated = vi.fn();
  const syncUsers = vi.fn().mockResolvedValue([account]);
  const onSynced = vi.fn();
  const api = { createUser, syncUsers } as unknown as ApiClient;

  render(
    <AdminPanel api={api} accounts={[]} onCreated={onCreated} onSynced={onSynced} />,
  );
  fireEvent.change(screen.getByLabelText("Фамилия, имя, отчество"), {
    target: { value: account.full_name },
  });
  fireEvent.change(screen.getByLabelText("Логин"), {
    target: { value: account.username },
  });
  fireEvent.change(screen.getByLabelText("Временный пароль"), {
    target: { value: "temporary123" },
  });
  fireEvent.click(screen.getByRole("button", { name: "Создать сотрудника" }));

  await waitFor(() =>
    expect(createUser).toHaveBeenCalledWith({
      username: account.username,
      full_name: account.full_name,
      password: "temporary123",
      roles: ["operator"],
    }),
  );
  expect(onCreated).toHaveBeenCalledWith(account);
  expect(
    await screen.findByText(`Пользователь ${account.full_name} создан.`),
  ).toBeInTheDocument();

  fireEvent.click(screen.getByRole("button", { name: "Обновить реестр" }));
  await waitFor(() => expect(syncUsers).toHaveBeenCalledOnce());
  expect(onSynced).toHaveBeenCalledWith([account]);
});
