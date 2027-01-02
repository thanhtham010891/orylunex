import { useLocation } from "react-router";
import { useSchedule } from "../features/schedules";
import { useTask } from "../features/tasks";
import { parseProject, type ProjectScope } from "../shared/lib/projectParam";
import type { IconName } from "../shared/ui/Icon";

/** The views of a scope: a project, or Home. */
export const VIEWS: [string, string, IconName][] = [
  ["Waiting for you", "/waiting", "message"],
  ["Schedules", "/schedules", "repeat"],
  ["Milestones", "/milestones", "diamond"],
  ["Activity", "/activity", "rotate"],
];

/** Pages about the project their address names in `?project=`, or about Home without it. */
const SCOPED = [...VIEWS.map(([, path]) => path), "/tasks/new", "/schedules/new"];

/**
 * The project shown: the one the address names, or that of the task or schedule on the page ("none": Home). Undefined
 * on a page about no project, and until that task or schedule has loaded: the page asks for it, this only reads it.
 */
export function useProjectShown(): ProjectScope | undefined {
  const { pathname, search } = useLocation();
  const [, kind, id] =
    /^\/(projects|tasks|schedules)\/([1-9]\d{0,14})(?:\/tasks|\/wiki(?:\/\w+)?|\/edit|\/orbit|\/files\/\d+)?$/.exec(
      pathname,
    ) ?? [];
  const task = useTask(kind === "tasks" ? Number(id) : 0, false).data;
  const schedule = useSchedule(kind === "schedules" ? Number(id) : 0, false).data;
  if (kind === "projects") return Number(id);
  const item = task ?? schedule;
  if (item) return item.project?.id ?? "none";
  if (pathname === "/") return "none";
  return SCOPED.includes(pathname) ? parseProject(new URLSearchParams(search).get("project")) : undefined;
}
