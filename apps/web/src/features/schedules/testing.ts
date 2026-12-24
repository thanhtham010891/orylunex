/** Test data of schedules (used by tests only). */
import type { Schedule } from "./types";

export function makeSchedule(fields: Partial<Schedule> = {}): Schedule {
  return {
    id: 1,
    title: "Weekly report",
    description: "",
    tags: [],
    priority: "medium",
    project_id: null,
    project: null,
    rule: {
      kind: "rule",
      trigger: "after_completion",
      basis: "due",
      frequency: "weekly",
      interval: 1,
      weekdays: [0],
      starts_on: "2026-12-07",
      until: null,
      max_runs: null,
      span_days: 0,
    },
    state: "active",
    next_run_at: null,
    created_at: "2026-12-01T00:00:00+00:00",
    updated_at: "2026-12-01T00:00:00+00:00",
    deleted_at: null,
    version: 1,
    run_count: 1,
    counts: { open: 1, in_progress: 0, done: 0, missed: 0, skipped: 0 },
    streak: 0,
    percent_done: 0,
    next_due: "2026-12-07",
    open_runs: [],
    ...fields,
  };
}
