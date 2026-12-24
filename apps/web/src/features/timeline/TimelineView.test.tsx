import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { dayNumber, fromDayNumber } from "../../shared/lib/dates";
import { orgTodayIso } from "../../shared/lib/orgDate";
import { fakeApi, renderApp } from "../../shared/test/render";
import { FINISHED_DAYS, TimelineView } from "./TimelineView";
import type { Timeline, TimelineTask } from "./types";

const task = (id: number): TimelineTask => ({
  id,
  title: `Task ${id}`,
  type: "normal",
  status: "open",
  status_id: null,
  priority: "medium",
  project_id: null,
  start_date: "2027-01-04",
  start_time: null,
  due: "2027-01-08",
  due_time: null,
  duration_days: 5,
  work_days: 5,
  blocked_by: id > 1 ? [id - 1] : [],
  slack_days: 0,
  critical: true,
  baseline_start: null,
  baseline_due: null,
  slip_days: null,
});

function timeline(count: number, conflicts: number): Timeline {
  const tasks = Array.from({ length: count }, (_, i) => task(i + 1));
  return {
    range: { start: "2027-01-04", end: "2027-01-08" },
    tasks,
    unscheduled: [],
    warnings: Array.from({ length: conflicts }, (_, i) => ({
      task: { id: i + 2, title: `Task ${i + 2}` },
      blocker: { id: i + 1, title: `Task ${i + 1}` },
      starts: "2027-01-04",
      starts_time: null,
      blocker_due: "2027-01-08",
      blocker_due_time: null,
    })) as Timeline["warnings"],
    baseline: null,
    critical_path: [],
    critical_path_days: 5,
    working_days: [0, 1, 2, 3, 4, 5, 6],
    holidays: [],
  };
}

async function open(data: Timeline) {
  fakeApi({ "GET /api/timeline": () => ({ body: data }) });
  renderApp(<TimelineView />);
  return screen.findByRole("list", { name: "Scheduled tasks" });
}

describe("TimelineView", () => {
  it("draws the rows near the window only, each with its place among all", async () => {
    const names = within(await open(timeline(500, 0))).getAllByRole("listitem");
    expect(names.length).toBeLessThan(60);
    expect(names[4]?.getAttribute("aria-posinset")).toBe("5");
    expect(names[4]?.getAttribute("aria-setsize")).toBe("500");
    expect(document.querySelectorAll("[data-bar-id]")).toHaveLength(names.length);
    // Scrolled down by 300 rows of 40 px.
    const body = document.querySelector<HTMLElement>(
      "[data-testid=timeline-chart] [style*='height: 20000px'].relative",
    );
    if (!body) throw new Error("no chart body");
    body.getBoundingClientRect = () => new DOMRect(0, -300 * 40, 0, 0);
    fireEvent.scroll(window);
    expect(screen.queryByRole("link", { name: "Task 1" })).toBeNull();
    expect(screen.getByRole("link", { name: "Task 301" })).toBeTruthy();
  });

  it("zooms out to weeks, and reads the zoom from the link", async () => {
    await open(timeline(3, 0));
    const zoom = screen.getByRole("group", { name: "Zoom" });
    expect(within(zoom).getByRole("button", { name: "Days" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.queryByTitle(/^Week of /)).toBeNull();
    fireEvent.click(within(zoom).getByRole("button", { name: "Weeks" }));
    expect(within(zoom).getByRole("button", { name: "Weeks" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.getAllByTitle(/^Week of /).length).toBeGreaterThan(0);
  });

  it("opens at the zoom of the link", async () => {
    fakeApi({ "GET /api/timeline": () => ({ body: timeline(3, 0) }) });
    renderApp(<TimelineView />, { route: "/?zoom=month" });
    const zoom = await screen.findByRole("group", { name: "Zoom" });
    expect(within(zoom).getByRole("button", { name: "Months" }).getAttribute("aria-pressed")).toBe("true");
  });

  it("shows the first five date conflicts, and all on request", async () => {
    await open(timeline(10, 8));
    const conflicts = within(screen.getByRole("region", { name: "Date conflicts" }));
    expect(conflicts.getByRole("heading", { name: "8 date conflicts" })).toBeTruthy();
    expect(conflicts.getAllByRole("listitem")).toHaveLength(5);
    fireEvent.click(conflicts.getByRole("button", { name: "Show all 8" }));
    expect(conflicts.getAllByRole("listitem")).toHaveLength(8);
  });

  it("has no button for a few conflicts", async () => {
    await open(timeline(10, 5));
    expect(screen.queryByRole("button", { name: /Show all/ })).toBeNull();
  });

  it("shows the first 50 tasks without a due date, and all on request", async () => {
    const unscheduled = Array.from({ length: 70 }, (_, i) => ({ ...task(i + 100), title: `Undated ${i}` }));
    await open({ ...timeline(1, 0), unscheduled });
    const undated = within(screen.getByRole("region", { name: "Without due date (70)" }));
    expect(undated.getAllByRole("listitem")).toHaveLength(50);
    fireEvent.click(undated.getByRole("button", { name: "Show all 70" }));
    expect(undated.getAllByRole("listitem")).toHaveLength(70);
    fireEvent.click(undated.getByRole("button", { name: "Show fewer" }));
    expect(undated.getAllByRole("listitem")).toHaveLength(50);
  });

  it("asks all tasks and Home for the finished tasks of the last days only, and for all on request", async () => {
    const calls = fakeApi({ "GET /api/timeline": () => ({ body: timeline(3, 0) }) });
    const since = fromDayNumber(dayNumber(orgTodayIso()) - FINISHED_DAYS);
    renderApp(<TimelineView project="none" />);
    const more = await screen.findByRole("button", { name: /^Show tasks finished before / });
    expect(calls.map((c) => [c.search.get("project"), c.search.get("done_since")])).toEqual([["none", since]]);
    fireEvent.click(more);
    await screen.findByRole("button", { name: /^Hide tasks finished before / });
    await waitFor(() => expect(calls).toHaveLength(2));
    expect(calls[1]?.search.get("done_since")).toBeNull();
  });

  it("shows a project's every finished task: its baseline compares them", async () => {
    const calls = fakeApi({ "GET /api/timeline": () => ({ body: timeline(3, 0) }) });
    renderApp(<TimelineView project={4} />);
    await screen.findByRole("list", { name: "Scheduled tasks" });
    expect(calls[0]?.search.get("done_since")).toBeNull();
    expect(screen.queryByRole("button", { name: /finished before/ })).toBeNull();
  });

  it("opens at months when a far date makes it long, and shows its days on request", async () => {
    const far = { ...timeline(1, 0), range: { start: "2027-01-04", end: "2032-02-08" } };
    fakeApi({ "GET /api/timeline": () => far });
    renderApp(<TimelineView />);
    const zoom = await screen.findByRole("group", { name: "Zoom" });
    const pressed = () => within(zoom).getByRole("button", { pressed: true }).textContent;
    expect(pressed()).toBe("Months");
    fireEvent.click(within(zoom).getByRole("button", { name: "Weeks" }));
    expect(pressed()).toBe("Weeks");
    fireEvent.click(within(zoom).getByRole("button", { name: "Days" }));
    expect(pressed()).toBe("Days");
  });
});
