import { describe, expect, it } from "vitest";

import { actionValueIssue, sessionStatusLabel } from "./training";

describe("training helpers", () => {
  it("rejects a setpoint that moves in the wrong direction", () => {
    expect(
      actionValueIssue(
        { action: "set_feed", direction: "decrease", max_value: 700 },
        1100,
        { feed_flow_m3_h: 1000 },
      ),
    ).toBe("параметр не уменьшен");
  });

  it("accepts an effective setpoint in the target range", () => {
    expect(
      actionValueIssue(
        { action: "set_feed", direction: "decrease", max_value: 700 },
        650,
        { feed_flow_m3_h: 1000 },
      ),
    ).toBeNull();
  });

  it("shows human-readable session statuses", () => {
    expect(sessionStatusLabel("running")).toBe("Выполняется");
    expect(sessionStatusLabel("completed")).toBe("Завершено");
  });
});
