import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { fakeApi, renderApp } from "../../shared/test/render";
import { slipText } from "./BaselineBar";
import { TimelineView } from "./TimelineView";
import type { Timeline, TimelineTask } from "./types";

const task: TimelineTask = {
  id: 1,
  title: "Design",
  type: "normal",
  status: "open",
  status_id: null,
  priority: "medium",
  project_id: 7,
  start_date: "2027-01-04",
  start_time: null,
  due: "2027-01-12",
  due_time: null,
  duration_days: 9,
  work_days: 7,
  blocked_by: [],
  slack_days: 0,
  critical: true,
  baseline_start: "2027-01-04",
  baseline_due: "2027-01-08",
  slip_days: 2,
};

const plan = (baseline: Timeline["baseline"]): Timeline => ({
  range: { start: "2027-01-04", end: "2027-01-12" },
  tasks: [baseline ? task : { ...task, baseline_start: null, baseline_due: null, slip_days: null }],
  unscheduled: [],
  warnings: [],
  baseline,
  critical_path: [1],
  critical_path_days: 7,
  working_days: [0, 1, 2, 3, 4],
  holidays: [],
});

const kept = { saved_at: "2026-12-15T09:00:00+00:00", end: "2027-01-08", end_now: "2027-01-12", slip_days: 2 };

function open(data: Timeline, project: number | "none" = 7) {
  const calls = fakeApi({
    "GET /api/timeline": () => ({ body: data }),
    "POST /api/projects/7/baseline": () => ({ body: { saved_at: kept.saved_at, tasks: 1 } }),
    "DELETE /api/projects/7/baseline": () => ({ status: 204 }),
  });
  renderApp(<TimelineView project={project} />);
  return calls;
}

describe("BaselineBar", () => {
  it("saves a first baseline at once", async () => {
    const calls = open(plan(null));
    const bar = await screen.findByRole("region", { name: "Baseline" });
    expect(bar.textContent).toContain("No baseline yet");
    fireEvent.click(within(bar).getByRole("button", { name: "Save baseline" }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST")).toBe(true));
    expect(await screen.findByText("Baseline saved with the dates of 1 task")).toBeTruthy();
  });

  it("says how far the plan's end moved, and draws where each task was", async () => {
    open(plan(kept));
    const bar = await screen.findByRole("region", { name: "Baseline" });
    expect(bar.textContent).toContain("2 working days later");
    expect(document.querySelector("[data-baseline-id='1']")).toBeTruthy();
    expect(screen.getByRole("link", { name: /2 working days later than the baseline/ })).toBeTruthy();
    expect(screen.getByText("+2d")).toBeTruthy();
    expect(screen.getByTitle("Where the task was when the baseline was saved").textContent).toBe(" Baseline");
  });

  it("asks before replacing or removing it", async () => {
    const calls = open(plan(kept));
    const bar = await screen.findByRole("region", { name: "Baseline" });

    fireEvent.click(within(bar).getByRole("button", { name: "Update baseline" }));
    fireEvent.click(screen.getByRole("button", { name: "Update" }));
    await waitFor(() => expect(calls.filter((c) => c.method === "POST")).toHaveLength(1));

    fireEvent.click(within(bar).getByRole("button", { name: "Remove" }));
    expect(screen.getByRole("heading", { name: "Remove the baseline?" })).toBeTruthy();
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Remove" }));
    await waitFor(() => expect(calls.some((c) => c.method === "DELETE")).toBe(true));
    expect(await screen.findByText("Baseline removed")).toBeTruthy();
  });

  it("says when no task has a due date any more", async () => {
    open({ ...plan({ ...kept, end_now: null, slip_days: null }), range: null, tasks: [] });
    const bar = await screen.findByRole("region", { name: "Baseline" });
    expect(bar.textContent).toContain("No task has a due date now");
    expect(within(bar).getByRole("button", { name: "Update baseline" })).toHaveProperty("disabled", true);
  });

  it("is only shown for a project, not Home", async () => {
    open(plan(null), "none");
    await screen.findByRole("list", { name: "Scheduled tasks" });
    expect(screen.queryByRole("region", { name: "Baseline" })).toBeNull();
  });

  it("words the move of the end", () => {
    expect(slipText(0, true)).toBe("on the same day");
    expect(slipText(-1, false)).toBe("1 day earlier");
    expect(slipText(3, true)).toBe("3 working days later");
  });
});
