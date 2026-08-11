import { render, screen } from "@testing-library/react";

import { MetricCard } from "./MetricCard";

test("renders alarm metric with units", () => {
  const { container } = render(
    <MetricCard label="Соли" value="7.2" unit="мг/л" state="alarm" />,
  );
  expect(screen.getByText("Соли")).toBeInTheDocument();
  expect(screen.getByText("7.2")).toBeInTheDocument();
  expect(container.firstChild).toHaveClass("metric--alarm");
});
