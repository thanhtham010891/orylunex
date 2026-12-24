import { fireEvent, screen } from "@testing-library/react";
import { useState } from "react";
import { it } from "vitest";
import { fromDayNumber, dayNumber } from "../../shared/lib/dates";
import { renderApp } from "../../shared/test/render";
import { profiler, report } from "../../shared/test/profile";
import { TimelineChart } from "./TimelineChart";
import type { Timeline, TimelineTask } from "./types";

// The timeline is not paged: 500 tasks over about four months, each blocked by the one before in chains of ten.
const start = dayNumber("2027-01-04");
const tasks: TimelineTask[] = Array.from({ length: 500 }, (_, i) => ({
  id: i + 1,
  title: `Task ${i + 1}`,
  type: i % 25 === 0 ? "milestone" : "normal",
  status: i % 7 === 0 ? "done" : "open",
  status_id: null,
  priority: "medium",
  project_id: 1,
  start_date: i % 25 === 0 ? null : fromDayNumber(start + (i % 120)),
  start_time: null,
  due: fromDayNumber(start + (i % 120) + 3),
  due_time: null,
  duration_days: 4,
  work_days: 4,
  blocked_by: i % 10 ? [i] : [],
  slack_days: i % 4,
  critical: i % 10 === 0,
  baseline_start: null,
  baseline_due: null,
  slip_days: null,
}));
const range = { start: "2027-01-04", end: fromDayNumber(start + 123) };
const data: Timeline = {
  range,
  tasks,
  unscheduled: [],
  warnings: [],
  baseline: null,
  critical_path: [],
  critical_path_days: 0,
  working_days: [0, 1, 2, 3, 4],
  holidays: [],
};

/** What a refetch does to the chart: its parent renders again with the same data. */
function Parent() {
  const [, setCount] = useState(0);
  return (
    <>
      <button type="button" onClick={() => setCount((n) => n + 1)}>
        Again
      </button>
      <TimelineChart data={data} range={range} />
    </>
  );
}

it("profiles the timeline of 500 tasks", async () => {
  const p = profiler("timeline");
  renderApp(p.wrap(<Parent />));
  report("timeline, 500 tasks", "mount", p.take());
  const again = screen.getByRole("button", { name: "Again" });
  report("timeline, 500 tasks", "parent renders again", await p.measure(() => fireEvent.click(again)));
}, 60_000);
