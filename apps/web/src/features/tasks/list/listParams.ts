import { useCallback } from "react";
import { useSearchParams } from "react-router";
import { LIMITS } from "../../../shared/api/limits";
import type { ProjectStatus } from "../../projects";
import { ASSIGNEE_NAME, asTag, PRIORITIES, type SearchFilters, TYPES } from "./searchQuery";
import { BOARD_SORTS, SORTS, STATUSES } from "./TaskToolbar";

/* The state of a task list kept in the URL: view, filters, search and sort. */

/** The parameters the search box sets: its text, tags, priority, types, overdue and assignee. */
const SEARCH_KEYS = ["q", "tag", "priority", "type", "overdue", "assignee"];

export const VIEWS = {
  list: { label: "List", icon: "list" },
  board: { label: "Board", icon: "board" },
  timeline: { label: "Timeline", icon: "timeline" },
  calendar: { label: "Calendar", icon: "calendar" },
} as const;
export type View = keyof typeof VIEWS;

function oneOf<T extends string>(value: string | null, allowed: readonly T[], fallback: T): T {
  return allowed.find((a) => a === value) ?? fallback;
}

/** The list's URL parameters, read safely; `statuses` are the project's, whose ids `status_id` may name. `oneOrder`: the
 * tasks are those of one project or of Home, so their board has a manual order. */
export function useListParams(statuses?: ProjectStatus[], oneOrder = false) {
  const [params, setParams] = useSearchParams();
  const statusIdParam = Number(params.get("status_id"));

  /** Sets one parameter (null removes it), replacing the history entry. */
  const update = useCallback(
    (key: string, value: string | null) =>
      setParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          if (value) next.set(key, value);
          else next.delete(key);
          return next;
        },
        { replace: true },
      ),
    [setParams],
  );
  /** Sets every filter of the search box at once. */
  const setSearch = useCallback(
    (filters: SearchFilters) =>
      setParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          for (const key of SEARCH_KEYS) next.delete(key);
          if (filters.text) next.set("q", filters.text);
          for (const tag of filters.tags) next.append("tag", tag);
          if (filters.priority) next.set("priority", filters.priority);
          if (filters.types.length) next.set("type", filters.types.join(","));
          if (filters.overdue) next.set("overdue", "true");
          if (filters.assignee) next.set("assignee", filters.assignee);
          return next;
        },
        { replace: true },
      ),
    [setParams],
  );
  /** Removes the search and the status filter; the view and the sort stay. */
  const clearFilters = useCallback(
    () =>
      setParams(
        (prev) => {
          const next = new URLSearchParams(prev);
          for (const key of [...SEARCH_KEYS, "status", "status_id"]) next.delete(key);
          return next;
        },
        { replace: true },
      ),
    [setParams],
  );
  const types = (params.get("type") ?? "").split(",");
  const assignee = params.get("assignee") ?? "";
  const search: SearchFilters = {
    text: params.get("q") ?? "",
    tags: [...new Set(params.getAll("tag").map(asTag))]
      .filter((tag): tag is string => tag !== undefined)
      .slice(0, LIMITS.tags),
    priority: PRIORITIES.find((p) => p === params.get("priority")),
    types: TYPES.filter((type) => types.includes(type)),
    overdue: params.get("overdue") === "true",
    assignee: ASSIGNEE_NAME.test(assignee) ? assignee : undefined,
  };

  // Object.keys of VIEWS are the View names.
  const view = oneOf(params.get("view"), Object.keys(VIEWS) as View[], "list");
  const sorts = view === "board" && oneOrder ? BOARD_SORTS : SORTS;
  const sortKeys = Object.keys(sorts);

  return {
    view,
    status: oneOf(params.get("status"), STATUSES, "all"),
    statusId: statuses?.some((s) => s.id === statusIdParam) ? statusIdParam : undefined,
    sorts,
    sortKey: oneOf(params.get("sort"), sortKeys, sortKeys[0] ?? "default"),
    /** The filters of the search box; values that cannot be filters are left out. */
    search,
    update,
    setSearch,
    clearFilters,
  };
}
