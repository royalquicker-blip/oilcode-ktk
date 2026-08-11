import { fireEvent, render, screen } from "@testing-library/react";
import { vi } from "vitest";

import { Login } from "./Login";

test("shows role-aware authentication form", () => {
  render(<Login onToken={vi.fn()} />);
  expect(screen.getByText("Тренажёр ЭЛОУ-АВТ")).toBeInTheDocument();
  expect(screen.getByLabelText("Пользователь")).toHaveValue("operator");
  fireEvent.change(screen.getByLabelText("Пользователь"), {
    target: { value: "instructor" },
  });
  expect(screen.getByLabelText("Пользователь")).toHaveValue("instructor");
});
