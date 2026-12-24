import { fireEvent, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { renderApp } from "../../shared/test/render";
import { countsWorkingDays } from "./chartParts";
import { TimelineChart } from "./TimelineChart";
import type { Timeline } from "./types";

// Mon Dec 28, 2026 to Fri Jan 8, 2027.
const range = { start: "2026-12-28", end: "2027-01-08" };
const data: Timeline = {
  range,
  tasks: [
    {
      id: 1,
      title: "Task 001",
      type: "normal",
      status: "open",
      status_id: null,
      priority: "medium",
      project_id: null,
      start_date: "2026-12-28",
      start_time: null,
      due: "2027-01-08",
      due_time: null,
      duration_days: 12,
      work_days: 9,
      blocked_by: [],
      slack_days: 0,
      critical: true,
      baseline_start: null,
      baseline_due: null,
      slip_days: null,
    },
  ],
  unscheduled: [],
  warnings: [],
  baseline: null,
  critical_path: [1],
  critical_path_days: 9,
  working_days: [0, 1, 2, 3, 4],
  holidays: [{ date: "2027-01-01", name: "New Year" }],
};

const shaded = (container: HTMLElement) => container.querySelectorAll('[aria-hidden="true"].bg-surface-2\\/70').length;

describe("TimelineChart", () => {
  it("shades a holiday on a working day like a weekend and names it on the day", () => {
    // The chart may widen its range to show today, so compare with the same chart without the holiday.
    const without = shaded(renderApp(<TimelineChart range={range} data={{ ...data, holidays: [] }} />).container);
    const { container } = renderApp(<TimelineChart range={range} data={data} />);
    expect(shaded(container)).toBe(without + 1);
    expect(screen.getByTitle("New Year").textContent).toBe("1");
  });

  it("a holiday on a weekend shades nothing more", () => {
    const without = shaded(renderApp(<TimelineChart range={range} data={{ ...data, holidays: [] }} />).container);
    const onSaturday = renderApp(
      <TimelineChart range={range} data={{ ...data, holidays: [{ date: "2027-01-02", name: "Sat" }] }} />,
    );
    expect(shaded(onSaturday.container)).toBe(without);
  });

  it("names weeks instead of days when zoomed out, and leaves the days off unshaded at months", () => {
    const { container } = renderApp(<TimelineChart range={range} data={data} zoom="week" />);
    expect(screen.getByTitle("Week of 2026-12-28").textContent).toBe("28");
    expect(screen.queryByTitle("New Year")).toBeNull();
    expect(shaded(container)).toBeGreaterThan(0);
    const months = renderApp(<TimelineChart range={range} data={data} zoom="month" />);
    expect(shaded(months.container)).toBe(0);
  });

  it("counts working days when some weekdays or holidays are off", () => {
    expect(countsWorkingDays({ working_days: [0, 1, 2, 3, 4, 5, 6], holidays: [] })).toBe(false);
    expect(countsWorkingDays({ working_days: [0, 1, 2, 3, 4, 5, 6], holidays: data.holidays })).toBe(true);
    expect(countsWorkingDays({ working_days: [0, 1, 2, 3, 4], holidays: [] })).toBe(true);
  });

  describe("picking an arrow", () => {
    const [first] = data.tasks;
    if (!first) throw new Error("the data above has a task");
    const linked: Timeline = {
      ...data,
      tasks: [
        { ...first, id: 1, title: "Design", due: "2026-12-31", critical: false },
        { ...first, id: 2, title: "Build", start_date: "2027-01-04", blocked_by: [1], critical: false },
        { ...first, id: 3, title: "Other", critical: false },
      ],
    };
    const bar = (id: number) => document.querySelector(`[data-bar-id="${id}"]`);
    const row = (title: string) => screen.getByRole("link", { name: title }).closest("li");

    it("shows which task the arrow joins to which, and clears on a second click or Escape", () => {
      renderApp(<TimelineChart range={range} data={linked} />);
      const arrow = screen.getByRole("button", { name: "Arrow from Design to Build" });
      expect(arrow.getAttribute("aria-pressed")).toBe("false");

      fireEvent.click(arrow);
      expect(arrow.getAttribute("aria-pressed")).toBe("true");
      expect(bar(1)?.getAttribute("data-picked")).toBe("from");
      expect(bar(2)?.getAttribute("data-picked")).toBe("to");
      expect(bar(3)?.getAttribute("data-picked")).toBeNull();
      expect(row("Design")?.textContent).toContain("From");
      expect(row("Build")?.textContent).toContain("To");
      // Said to screen readers, which do not see the rings.
      expect(screen.getByText("Design to Build").getAttribute("role")).toBe("status");

      fireEvent.click(arrow);
      expect(arrow.getAttribute("aria-pressed")).toBe("false");
      expect(bar(1)?.getAttribute("data-picked")).toBeNull();

      fireEvent.keyDown(arrow, { key: "Enter" });
      expect(arrow.getAttribute("aria-pressed")).toBe("true");
      fireEvent.keyDown(document, { key: "Escape" });
      expect(arrow.getAttribute("aria-pressed")).toBe("false");
      expect(row("Design")?.textContent).not.toContain("From");
    });

    it("clears when the user clicks anywhere else", () => {
      renderApp(<TimelineChart range={range} data={linked} />);
      const arrow = screen.getByRole("button", { name: "Arrow from Design to Build" });
      fireEvent.click(arrow);
      fireEvent.pointerDown(document.body);
      expect(arrow.getAttribute("aria-pressed")).toBe("false");
    });
  });
});
