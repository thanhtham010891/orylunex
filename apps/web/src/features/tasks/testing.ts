/** Test data of tasks (used by tests only). */
import type { Task } from "./types";

export function makeTask(fields: Partial<Task> = {}): Task {
  return {
    id: 1,
    type: "normal",
    title: "Task",
    description: "",
    priority: "medium",
    status: "open",
    status_id: null,
    status_info: null,
    resume_on: null,
    completed_at: null,
    due: null,
    due_at: null,
    tags: [],
    project_id: null,
    project: null,
    assignee_id: null,
    assignee: null,
    schedule: null,
    schedule_timezone: null,
    blocked_by: { total: 0, open: 0 },
    attachments: 0,
    overdue: false,
    created_at: "2026-12-01T00:00:00+00:00",
    updated_at: "2026-12-01T00:00:00+00:00",
    deleted_at: null,
    version: 1,
    start_date: null,
    start_time: null,
    due_time: null,
    ...fields,
  };
}
