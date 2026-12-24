import { skipToken, useMutation, useQuery } from "@tanstack/react-query";
import { json, page, qs, request, send } from "../../shared/api/http";
import { keys, useInvalidateAll } from "../../shared/api/keys";
import { usePages } from "../../shared/api/usePages";
import type { Rule, RunPreview, RunRef, Schedule, ScheduleEvent, ScheduleInput, ScheduleState } from "./types";

export interface ScheduleQuery {
  /** Project id, or "none" for schedules without a project. Omit for all. */
  project?: number | "none";
  state?: ScheduleState;
}

/** Runs of a schedule loaded at a time. */
const RUNS_PAGE = 50;

/** Schedules of the trash loaded at a time. */
const SCHEDULE_TRASH_PAGE = 50;

export const schedulesApi = {
  list: (query: ScheduleQuery = {}) => json<Schedule[]>(`/api/schedules${qs(query)}`),
  /** The first `limit` schedules, with how many match in all. */
  first: (query: ScheduleQuery, limit: number, signal?: AbortSignal) =>
    page<Schedule>(`/api/schedules${qs({ ...query, limit })}`, { signal }),
  get: (id: number) => json<Schedule>(`/api/schedules/${id}`),
  create: (data: ScheduleInput) => json<Schedule>("/api/schedules", send("POST", data)),
  /** `version` is the version the change is based on; a newer stored version gives a 409. */
  update: (id: number, version: number, data: Partial<ScheduleInput>) =>
    json<Schedule>(`/api/schedules/${id}`, send("PATCH", { ...data, version })),
  /** `scheduleId`: the schedule being edited; its next runs go on after the runs it has. */
  preview: (rule: Rule, count: number, scheduleId?: number) =>
    json<RunPreview[]>("/api/schedules/preview", send("POST", { rule, count, schedule_id: scheduleId })),
  pause: (id: number) => json<Schedule>(`/api/schedules/${id}/pause`, send("POST")),
  resume: (id: number) => json<Schedule>(`/api/schedules/${id}/resume`, send("POST")),
  /** One page of a schedule's runs, newest first, with their number. */
  runs: (id: number, offset = 0, limit = RUNS_PAGE, signal?: AbortSignal) =>
    page<RunRef>(`/api/schedules/${id}/runs${qs({ limit, offset: offset || undefined })}`, { signal }),
  history: (id: number, query: { limit?: number; offset?: number } = {}, signal?: AbortSignal) =>
    page<ScheduleEvent>(`/api/schedules/${id}/history${qs(query)}`, { signal }),
  /** Moves the schedule and all its runs to the trash and returns it. */
  remove: (id: number) => json<Schedule>(`/api/schedules/${id}`, send("DELETE")),
  restore: (id: number) => json<Schedule>(`/api/schedules/${id}/restore`, send("POST")),
  /** Moves every fixed schedule (active or paused) in zone `from` to zone `to`; returns how many changed. */
  moveTimeZone: (from: string, to: string) =>
    json<{ changed: number }>("/api/schedules/timezone", send("POST", { from, to })),
  trash: {
    /** One page of the trash's schedules, most recently deleted first, with their number. */
    list: (offset = 0, limit = SCHEDULE_TRASH_PAGE, signal?: AbortSignal) =>
      page<Schedule>(`/api/trash/schedules${qs({ limit, offset: offset || undefined })}`, { signal }),
    purge: (id: number) => request(`/api/trash/schedules/${id}`, send("DELETE")),
  },
};

/* ---------------- queries ---------------- */

export const useSchedules = (query: ScheduleQuery = {}) =>
  useQuery({ queryKey: keys.schedules(query), queryFn: () => schedulesApi.list(query) });

/** With `enabled` false, only what another part of the page asks for. */
export const useSchedule = (id: number, enabled = true) =>
  useQuery({ queryKey: keys.schedule(id), queryFn: () => schedulesApi.get(id), enabled });

/** The runs of a schedule, newest first, `RUNS_PAGE` at a time: `more` loads the next ones. */
export const useScheduleRuns = (id: number) =>
  usePages(keys.scheduleRuns(id), (offset, signal) => schedulesApi.runs(id, offset, RUNS_PAGE, signal));

/** The next runs of a rule being edited; `null` while the rule is not complete. For a saved schedule
 * (`scheduleId`), they go on after its runs. */
export const useRulePreview = (rule: Rule | null, count = 5, scheduleId?: number) =>
  useQuery({
    queryKey: keys.schedulePreview(rule, count, scheduleId),
    queryFn: rule ? () => schedulesApi.preview(rule, count, scheduleId) : skipToken,
    placeholderData: (prev) => prev,
    staleTime: 60_000,
  });

/** The schedules in the trash, `SCHEDULE_TRASH_PAGE` at a time: `more` loads the next ones. */
export const useScheduleTrashPages = () =>
  usePages(keys.scheduleTrashPages, (offset, signal) => schedulesApi.trash.list(offset, SCHEDULE_TRASH_PAGE, signal));

/** How many schedules are active, from the total of a list of one. */
export const useActiveScheduleCount = (project?: number | "none") =>
  useQuery({
    queryKey: keys.activeScheduleCount(project),
    queryFn: ({ signal }) => schedulesApi.first({ project, state: "active" }, 1, signal),
    select: (first) => first.total,
  });

/** How many schedules the trash holds, without loading them. */
export const useScheduleTrashCount = () =>
  useQuery({
    queryKey: keys.scheduleTrashCount,
    queryFn: ({ signal }) => schedulesApi.trash.list(0, 1, signal),
    select: (first) => first.total,
  });

const HISTORY_PAGE = 20;

/** Schedule events, newest first, loaded page by page. */
export const useScheduleHistory = (id: number) =>
  usePages(keys.scheduleHistory(id), (offset, signal) =>
    schedulesApi.history(id, { limit: HISTORY_PAGE, offset: offset || undefined }, signal),
  );

/* ---------------- mutations ---------------- */

export function useSaveSchedule() {
  const invalidate = useInvalidateAll();
  return useMutation({
    /** `base` is the version being edited (null when creating). */
    mutationFn: ({ base, data }: { base: { id: number; version: number } | null; data: ScheduleInput }) =>
      base === null ? schedulesApi.create(data) : schedulesApi.update(base.id, base.version, data),
    onSettled: invalidate,
  });
}

function useScheduleAction(action: (id: number) => Promise<unknown>) {
  const invalidate = useInvalidateAll();
  return useMutation({ mutationFn: action, onSettled: invalidate });
}

export const usePauseSchedule = () => useScheduleAction(schedulesApi.pause);
export const useResumeSchedule = () => useScheduleAction(schedulesApi.resume);
export const useTrashSchedule = () => useScheduleAction(schedulesApi.remove);
export const useRestoreSchedule = () => useScheduleAction(schedulesApi.restore);
export const usePurgeSchedule = () => useScheduleAction(schedulesApi.trash.purge);

export function useMoveScheduleTimeZone() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: ({ from, to }: { from: string; to: string }) => schedulesApi.moveTimeZone(from, to),
    onSettled: invalidate,
  });
}
