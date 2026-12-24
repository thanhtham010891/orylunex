import { useMutation, useQuery } from "@tanstack/react-query";
import { json, qs, request, send } from "../../shared/api/http";
import { keys, useInvalidateAll } from "../../shared/api/keys";
import type { Timeline } from "./types";

export const timelineApi = {
  /** `doneSince`: leave out the finished tasks due (or, undated, finished) before this day; unfinished ones all stay. */
  get: (project?: number | "none", signal?: AbortSignal, doneSince?: string) =>
    json<Timeline>(`/api/timeline${qs({ project, done_since: doneSince })}`, { signal }),
  /** Keeps the dates of the project's dated tasks as its baseline, in place of the one before. */
  saveBaseline: (projectId: number) =>
    json<{ saved_at: string; tasks: number }>(`/api/projects/${projectId}/baseline`, send("POST")),
  clearBaseline: (projectId: number) => request(`/api/projects/${projectId}/baseline`, send("DELETE")),
};

export const useTimeline = (project?: number | "none", doneSince?: string) =>
  useQuery({
    queryKey: doneSince ? [...keys.timeline(project), doneSince] : keys.timeline(project),
    queryFn: ({ signal }) => timelineApi.get(project, signal, doneSince),
  });

export function useBaselineMutations(projectId: number) {
  const invalidate = useInvalidateAll();
  return {
    save: useMutation({ mutationFn: () => timelineApi.saveBaseline(projectId), onSettled: invalidate }),
    clear: useMutation({ mutationFn: () => timelineApi.clearBaseline(projectId), onSettled: invalidate }),
  };
}
