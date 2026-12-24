import { skipToken, useMutation, useQuery } from "@tanstack/react-query";
import { json, request, send } from "../../shared/api/http";
import { keys, useInvalidateAll } from "../../shared/api/keys";
import type { DueMove, TaskSummary } from "../tasks";
import type { Dependencies, Shift } from "./types";

export const dependenciesApi = {
  list: (taskId: number) => json<Dependencies>(`/api/tasks/${taskId}/dependencies`),
  add: (taskId: number, blockedById: number) =>
    json<TaskSummary>(`/api/tasks/${taskId}/dependencies`, send("POST", { blocked_by_id: blockedById })),
  remove: (taskId: number, blockedById: number) =>
    request(`/api/tasks/${taskId}/dependencies/${blockedById}`, send("DELETE")),
  /** What would move if the tasks that follow a task moved as its due date did; saves nothing. */
  previewShift: (taskId: number, move: DueMove) =>
    json<Shift>(
      `/api/tasks/${taskId}/followers/shift`,
      send("POST", { old_date: move.from, new_date: move.to, dry_run: true }),
    ),
  /** Moves the tasks of `preview`, at the versions and to the dates it showed: if anything changed meanwhile, none moves (409). */
  shiftFollowers: (taskId: number, move: DueMove, preview: Shift) =>
    json<Shift>(
      `/api/tasks/${taskId}/followers/shift`,
      send("POST", {
        old_date: move.from,
        new_date: move.to,
        dry_run: false,
        tasks: preview.tasks.map((t) => ({ id: t.id, version: t.version })),
        plan: preview.plan,
      }),
    ),
};

/** `enabled` false: none asked (a run of a schedule has no dependencies). */
export const useDependencies = (taskId: number, enabled = true) =>
  useQuery({
    queryKey: keys.dependencies(taskId),
    queryFn: enabled ? () => dependenciesApi.list(taskId) : skipToken,
  });

/** What would move: a dry run, which saves nothing. */
export const useShiftPreview = (taskId: number, move: DueMove | null) =>
  useQuery({
    queryKey: keys.shiftPreview(taskId, move?.from ?? "", move?.to ?? ""),
    queryFn: move ? () => dependenciesApi.previewShift(taskId, move) : skipToken,
  });

export function useShiftFollowers(taskId: number) {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: ({ move, preview }: { move: DueMove; preview: Shift }) =>
      dependenciesApi.shiftFollowers(taskId, move, preview),
    onSettled: invalidate,
  });
}

export function useDependencyMutations(taskId: number) {
  const invalidate = useInvalidateAll();
  return {
    add: useMutation({
      mutationFn: (blockedById: number) => dependenciesApi.add(taskId, blockedById),
      onSettled: invalidate,
    }),
    remove: useMutation({
      mutationFn: (blockedById: number) => dependenciesApi.remove(taskId, blockedById),
      onSettled: invalidate,
    }),
  };
}
