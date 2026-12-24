import { describe, it } from "vitest";
import { expectCancelledOnChange } from "../../shared/test/cancel";
import { useCalendarTasks } from "./api";

describe("the calendar", () => {
  it("cancels the month it no longer shows", () =>
    expectCancelledOnChange((m) => useCalendarTasks(undefined, m === "a" ? "2026-12-01" : "2027-01-01", "2027-02-01")));
});
