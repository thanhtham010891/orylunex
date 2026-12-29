import { queryOptions, useMutation, useQuery } from "@tanstack/react-query";
import { json, page, qs, request, send } from "../../shared/api/http";
import { keys, useInvalidateAll } from "../../shared/api/keys";
import { usePages } from "../../shared/api/usePages";
import type { OldDescription, Project, ProjectEvent, ProjectInput, ProjectStatusInput } from "./types";

/** Entries of a project's history loaded at a time. */
const HISTORY_PAGE = 20;

export const projectsApi = {
  list: () => json<Project[]>("/api/projects"),
  get: (id: number) => json<Project>(`/api/projects/${id}`),
  create: (data: ProjectInput) => json<Project>("/api/projects", send("POST", data)),
  update: (id: number, version: number, data: Partial<ProjectInput>) =>
    json<Project>(`/api/projects/${id}`, send("PATCH", { ...data, version })),
  remove: (id: number) => request(`/api/projects/${id}`, send("DELETE")),
  setStatuses: (id: number, version: number, statuses: ProjectStatusInput[]) =>
    json<Project>(`/api/projects/${id}/statuses`, send("PUT", { version, statuses })),
  /** Stops (or lets again) the agents of the project changing anything in it. */
  setAgentsPaused: (id: number, version: number, paused: boolean) =>
    json<Project>(`/api/projects/${id}/${paused ? "pause" : "resume"}`, send("POST", { version })),
  statusUsage: (id: number) => json<Record<string, number>>(`/api/projects/${id}/statuses/usage`),
  /** One page of the project's own history, newest first, with how many entries there are in all. */
  history: (id: number, offset = 0, signal?: AbortSignal) =>
    page<ProjectEvent>(`/api/projects/${id}/history${qs({ limit: HISTORY_PAGE, offset: offset || undefined })}`, {
      signal,
    }),
};

export const projectsQuery = queryOptions({ queryKey: keys.projects, queryFn: projectsApi.list });
export const useProjects = () => useQuery(projectsQuery);

export const useProject = (id: number) => useQuery({ queryKey: keys.project(id), queryFn: () => projectsApi.get(id) });

/**
 * The same, shown at once from the list of the projects while its own request is on the way: that one still says
 * whether the project exists. To look at only: a form starts from `useProject`, whose version is the latest.
 */
export function useListedProject(id: number) {
  const { data: projects } = useProjects();
  return useQuery({
    queryKey: keys.project(id),
    queryFn: () => projectsApi.get(id),
    placeholderData: projects?.find((project) => project.id === id),
  });
}

export const useProjectHistory = (id: number) =>
  usePages(keys.projectHistory(id), (offset, signal) => projectsApi.history(id, offset, signal));

/** The description before and after one change of it. */
export const useOldDescription = (id: number, event: number) =>
  useQuery({
    queryKey: keys.oldDescription(id, event),
    queryFn: () => json<OldDescription>(`/api/projects/${id}/history/${event}`),
  });

export function useSaveProject() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: ({ base, data }: { base: { id: number; version: number } | null; data: ProjectInput }) =>
      base === null ? projectsApi.create(data) : projectsApi.update(base.id, base.version, data),
    onSettled: invalidate,
  });
}

/** Saves a project's description alone, as its page edits it in place. */
export function useSetProjectDescription() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: ({ id, version, description }: { id: number; version: number; description: string }) =>
      projectsApi.update(id, version, { description }),
    onSettled: invalidate,
  });
}

/**
 * `onDeleted` runs before the refetch, even if the caller is gone by then: the refetch makes the project's page show
 * "not found", which unmounts whatever asked for the delete, and the callbacks of `mutate` with it.
 */
export function useDeleteProject(onDeleted?: () => void) {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: (id: number) => projectsApi.remove(id),
    onSuccess: onDeleted,
    onSettled: invalidate,
  });
}

/** Replaces a project's statuses; tasks of removed statuses move to the first status left in their category. */
export function useSetProjectStatuses() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: ({ id, version, statuses }: { id: number; version: number; statuses: ProjectStatusInput[] }) =>
      projectsApi.setStatuses(id, version, statuses),
    onSettled: invalidate,
  });
}

/** Pauses or resumes the agents of a project: read only while paused. */
export function useSetAgentsPaused() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: ({ id, version, paused }: { id: number; version: number; paused: boolean }) =>
      projectsApi.setAgentsPaused(id, version, paused),
    onSettled: invalidate,
  });
}

/** Number of tasks (trash included) per status id, for the statuses that have any. */
export const fetchStatusUsage = projectsApi.statusUsage;
