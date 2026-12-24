import { describe, expect, it } from "vitest";
import {
  barTone,
  countsWorkingDays,
  DAY,
  dayFraction,
  geometryOf,
  scrollToToday,
  spanLabel,
  ZOOMS,
} from "./chartParts";
import { dayNumber } from "../../shared/lib/dates";
import type { TimelineTask } from "./types";

const task: TimelineTask = {
  id: 1,
  title: "Task",
  type: "normal",
  status: "open",
  status_id: null,
  priority: "medium",
  project_id: null,
  start_date: "2026-12-15",
  start_time: "09:00",
  due: "2026-12-15",
  due_time: "11:00",
  duration_days: 1,
  work_days: 1,
  blocked_by: [],
  slack_days: 0,
  critical: false,
  baseline_start: null,
  baseline_due: null,
  slip_days: null,
};

describe("chart parts", () => {
  it("place a time of day within its day", () => {
    expect(dayFraction("00:00")).toBe(0);
    expect(dayFraction("12:00")).toBe(0.5);
    expect(dayFraction("18:00")).toBe(0.75);
  });

  it("scroll to today with a quarter of the calendar before it, and never before the first day", () => {
    const today = dayNumber("2026-12-15");
    const starting = (start: string) => geometryOf([], { start, end: "2027-03-01" }, today);
    // The chart begins two days before its range: 2026-11-13.
    expect(scrollToToday(starting("2026-11-15"), today, 400)).toBe(32 * DAY - 100);
    expect(scrollToToday(starting("2026-12-15"), today, 400)).toBe(0);
  });

  it("draw a day as wide as the zoom says", () => {
    const today = dayNumber("2026-12-15");
    const weeks = geometryOf([task], { start: "2026-12-15", end: "2026-12-16" }, today, ZOOMS.week.px);
    expect(weeks.day).toBe(10);
    expect(weeks.width).toBe(weeks.days * 10);
    // The task starts at 09:00 on the third day of the chart.
    expect(weeks.startX(task)).toBeCloseTo((2 + 9 / 24) * 10);
    expect(scrollToToday(weeks, today + 40, 400)).toBe(42 * 10 - 100);
  });

  it("label a span, with the date once when it fits in one day", () => {
    expect(spanLabel(task)).toMatch(/09:00 – 11:00$/);
    expect(spanLabel({ ...task, due: "2026-12-16" })).toMatch(/09:00 – .*2026.*11:00$/);
    expect(spanLabel({ ...task, start_date: null, start_time: null })).not.toContain("–");
  });

  it("color done, critical, longest and pending bars apart", () => {
    expect(barTone({ ...task, status: "done" }, "chain")).toContain("bg-success");
    expect(barTone(task, "chain")).toContain("bg-danger");
    expect(barTone(task, "longest")).toContain("ring-danger");
    expect(barTone({ ...task, status: "pending" }, null)).toContain("repeating-linear-gradient");
  });

  it("count working days only when some days are off", () => {
    expect(countsWorkingDays({ working_days: [0, 1, 2, 3, 4, 5, 6], holidays: [] })).toBe(false);
    expect(countsWorkingDays({ working_days: [0, 1, 2, 3, 4], holidays: [] })).toBe(true);
    expect(
      countsWorkingDays({ working_days: [0, 1, 2, 3, 4, 5, 6], holidays: [{ date: "2027-01-01", name: "" }] }),
    ).toBe(true);
  });
});
