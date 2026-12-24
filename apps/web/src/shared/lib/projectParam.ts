import { useSearchParams } from "react-router";

/** What a view is about: one project (its id), or Home ("none"), the tasks without a project. */
export type ProjectScope = number | "none";

/** The scope a `?project=` of the address names: a project's id, else Home (no project, or "none"). */
export function parseProject(value: string | null): ProjectScope {
  return value && /^[1-9]\d{0,14}$/.test(value) ? Number(value) : "none";
}

/** The scope of the page, from its `?project=`. */
export const useProjectParam = () => parseProject(useSearchParams()[0].get("project"));

/** The address of a view in a scope: `/activity` for Home, `/activity?project=3` for a project. */
export const scoped = (path: string, project: ProjectScope) =>
  project === "none" ? path : `${path}?project=${project}`;
