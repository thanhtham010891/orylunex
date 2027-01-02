import { useQuery } from "@tanstack/react-query";
import { json, qs } from "../../shared/api/http";
import { keys } from "../../shared/api/keys";
import type { components } from "../../shared/api/schema";

export type LeftToPeople = components["schemas"]["LeftToPeopleOut"];

/** What the agents of a project leave alone: the tasks they do not see, and the milestones that wait for people. With
 * `task`: only whether they do not see that one. */
export const useLeftToPeople = (project: number | undefined, task?: number) =>
  useQuery({
    queryKey: keys.leftToPeople(project ?? 0, task),
    queryFn: ({ signal }) => json<LeftToPeople>(`/api/team/left-to-people${qs({ project, task })}`, { signal }),
    enabled: project !== undefined,
    // A remark beside the page: without it, the page says nothing.
    meta: { ownNotice: true },
  }).data;
