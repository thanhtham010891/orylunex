/** Test data of projects (used by tests only). */
import type { Project, ProjectStatus } from "./types";

export const DEV_STATUSES: ProjectStatus[] = [
  { id: 1, name: "To do", color: "slate", category: "open", position: 0 },
  { id: 2, name: "In progress", color: "blue", category: "in_progress", position: 0 },
  { id: 5, name: "Review", color: "violet", category: "in_progress", position: 1 },
  { id: 3, name: "On hold", color: "amber", category: "pending", position: 0 },
  { id: 4, name: "Done", color: "green", category: "done", position: 0 },
];

export function makeProject(fields: Partial<Project> = {}): Project {
  return {
    id: 1,
    name: "Dev",
    code: "DEV",
    description: "",
    color: "indigo",
    task_count: 0,
    unfinished_count: 0,
    statuses: DEV_STATUSES,
    created_at: "2026-12-01T00:00:00+00:00",
    updated_at: "2026-12-01T00:00:00+00:00",
    description_updated_at: "2026-12-01T00:00:00+00:00",
    agents_paused_at: null,
    version: 3,
    ...fields,
  };
}
