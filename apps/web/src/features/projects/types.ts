import type { components } from "../../shared/api/schema";

/** The project types of the API, generated from its OpenAPI document (shared/api/schema.d.ts). */
type Schemas = components["schemas"];

export type ProjectColor = Schemas["ProjectOut"]["color"];

/** The swatch of each color; `satisfies` fails the build when the API adds a color without one. */
export const PROJECT_COLORS = {
  slate: "#64748b",
  red: "#ef4444",
  orange: "#f97316",
  amber: "#f59e0b",
  green: "#22c55e",
  teal: "#14b8a6",
  blue: "#3b82f6",
  indigo: "#6366f1",
  violet: "#8b5cf6",
  pink: "#ec4899",
} as const satisfies Record<ProjectColor, string>;

export type ProjectSummary = Schemas["ProjectSummaryOut"];

/** The fixed categories every status belongs to, in workflow order. */
export type StatusCategory = Schemas["ProjectStatusOut"]["category"];
export const CATEGORIES: StatusCategory[] = ["open", "in_progress", "pending", "done"];

/** A status of a project: a name and color inside one category. The first of a category is its default. */
export type ProjectStatus = Schemas["ProjectStatusOut"];

/** A status as the editor sends it: without `id` it is new. */
export interface ProjectStatusInput {
  id?: number;
  name: string;
  color: ProjectColor;
  category: StatusCategory;
}

/** `statuses` are in display order: by category, then position. */
export type Project = Schemas["ProjectOut"];

export interface ProjectInput {
  name: string;
  /** Left out, the server makes one from the name. */
  code?: string;
  /** Left out, a saved project keeps the one it has. */
  description?: string;
  color: ProjectColor;
}

export interface ProjectRef {
  id: number;
  name: string;
}

/** A project's description before and after one change of it. */
export type OldDescription = Schemas["BriefTextsOut"];

/** One entry of a project's own history; a change of its description by its lengths in characters (0: none), with
 * the person who agreed to it when an agent proposed it. */
export type ProjectEvent = Omit<Schemas["ProjectEventOut"], "type" | "changes"> &
  (
    | { type: "brief_changed"; changes: { description: { from: number; to: number }; agreed_by?: { name: string } } }
    | { type: "agents_paused" | "agents_resumed" | "orbit_configured"; changes: Record<string, never> }
    | { type: "orbit_started" | "orbit_force_stopped"; changes: Record<string, never> }
    | { type: "orbit_stopped"; changes: { reason?: string } }
  );
