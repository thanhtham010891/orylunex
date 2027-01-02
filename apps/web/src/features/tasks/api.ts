import {
  type InfiniteData,
  type QueryClient,
  queryOptions,
  useInfiniteQuery,
  useMutation,
  useQuery,
  useQueryClient,
} from "@tanstack/react-query";
import { useCallback } from "react";
import { type Page, json, page, qs, request, send } from "../../shared/api/http";
import { keys, useInvalidateAll } from "../../shared/api/keys";
import { blockingError } from "../../shared/api/refresh";
import { usePages } from "../../shared/api/usePages";
import { sharePagesById } from "../../shared/lib/shareById";
import { taskPage } from "./taskPages";
import type {
  BulkChanges,
  Place,
  StatusChange,
  Stats,
  Actor,
  TagCount,
  Task,
  TaskEdit,
  TaskInput,
  TaskMentions,
  TaskQuery,
  TaskStatus,
} from "./types";

const versionsOf = (tasks: Pick<Task, "id" | "version">[]) => tasks.map(({ id, version }) => ({ id, version }));

/** Tasks of the trash loaded at a time. */
const TRASH_PAGE = 50;

export const tasksApi = {
  /** `signal`: the query's, so a list nobody waits for any more (another filter, another month) is cancelled.
   * `total` is counted on the first page (no `offset`) only: read it there. */
  list: (query: TaskQuery = {}, signal?: AbortSignal): Promise<Page<Task>> =>
    page<Task>(`/api/tasks${qs(query)}`, { signal }),
  get: (id: number) => json<Task>(`/api/tasks/${id}`),
  /** The tasks its description mentions, and the newest 50 that mention it. */
  mentions: (id: number, signal?: AbortSignal) => json<TaskMentions>(`/api/tasks/${id}/mentions`, { signal }),
  create: (data: TaskInput) => json<Task>("/api/tasks", send("POST", data)),
  /** `version` is the version the change is based on; a newer stored version gives a 409. */
  update: (
    id: number,
    version: number,
    data: Partial<TaskInput> & {
      status?: TaskStatus;
      status_id?: number;
      resume_on?: string | null;
      assignee_id?: number | null;
    },
  ) => json<Task>(`/api/tasks/${id}`, send("PATCH", { ...data, version })),
  /** Puts the task next to another one in the manual order; a status change goes with the task's version. */
  move: (id: number, place: Place, change?: StatusChange & { version: number }) =>
    json<Task>(`/api/tasks/${id}/move`, send("POST", { ...place, ...change })),
  /** Moves the task to the trash and returns it; a newer stored `version` gives a 409. */
  remove: (id: number, version: number) => json<Task>(`/api/tasks/${id}${qs({ version })}`, send("DELETE")),
  restore: (id: number) => json<Task>(`/api/tasks/${id}/restore`, send("POST")),
  stats: (project?: number | "none") => json<Stats>(`/api/stats${qs({ project })}`),
  /** The tags in use, most used first. */
  tags: () => json<TagCount[]>("/api/tags"),
  /** Everyone a task can be assigned to, the people first. */
  actors: () => json<Actor[]>("/api/actors"),
  /** Several tasks at once, all or none: each with the version the change is based on. */
  bulk: {
    update: (tasks: Pick<Task, "id" | "version">[], changes: BulkChanges) =>
      json<Task[]>("/api/tasks/bulk", send("POST", { tasks: versionsOf(tasks), changes })),
    trash: (tasks: Pick<Task, "id" | "version">[]) =>
      json<Task[]>("/api/tasks/bulk/trash", send("POST", { tasks: versionsOf(tasks) })),
    restore: (ids: number[]) => json<Task[]>("/api/tasks/bulk/restore", send("POST", { ids })),
  },
  trash: {
    /** One page of the trash, most recently deleted first, with the number of tasks in it. */
    list: (offset = 0, limit = TRASH_PAGE, signal?: AbortSignal) =>
      page<Task>(`/api/trash${qs({ limit, offset: offset || undefined })}`, { signal }),
    purge: (id: number) => request(`/api/trash/${id}`, send("DELETE")),
    empty: () => json<{ deleted: number }>("/api/trash", send("DELETE")),
  },
};

/* ---------------- queries ---------------- */

export const useTasks = (query: TaskQuery, enabled = true) =>
  useQuery({
    enabled,
    queryKey: keys.tasks(query),
    queryFn: ({ signal }) => tasksApi.list(query, signal),
    placeholderData: (prev) => prev,
  });

/** The tags in use, offered while typing one so the same tag is not written two ways. The server counts them over all
 * tasks: where nothing shows them yet, not `enabled`. */
export const useTags = (enabled = true) => useQuery({ queryKey: keys.tags, queryFn: tasksApi.tags, enabled });

/** The people and the agents, offered when assigning a task or searching for `@name`. */
export const useActors = () => useQuery({ queryKey: keys.actors, queryFn: tasksApi.actors });

/** Tasks a list or a board column loads at a time. */
export const TASK_PAGE = 50;

type TaskPages = InfiniteData<Page<Task>, number>;

/**
 * A task list loaded `size` tasks at a time: `more` loads the next ones, `tasks` are all those loaded so far. A new
 * filter or sort starts again from the first page, and keeps the old tasks on screen until it arrives. With `enabled`
 * false, nothing is loaded.
 */
export function useTaskPages(query: Omit<TaskQuery, "limit" | "offset">, size = TASK_PAGE, enabled = true) {
  const client = useQueryClient();
  const queryKey = keys.taskPages({ ...query, limit: size });
  const { data, isLoading, error, hasNextPage, fetchNextPage, isFetchingNextPage } = useInfiniteQuery({
    queryKey,
    queryFn: ({ pageParam, signal }) =>
      taskPage(
        {
          offset: pageParam,
          size,
          shown: (client.getQueryData<TaskPages>(queryKey)?.pages.length ?? 1) * size,
          signal,
        },
        (offset, limit) => tasksApi.list({ ...query, limit, offset: offset || undefined }, signal),
      ),
    enabled,
    initialPageParam: 0,
    // The server counts the tasks on the first page only.
    getNextPageParam: (last, pages) => {
      const loaded = pages.reduce((n, p) => n + p.items.length, 0);
      return last.items.length > 0 && loaded < (pages[0]?.total ?? 0) ? loaded : undefined;
    },
    placeholderData: (prev) => prev,
    // The option is not typed: it gets this query's own data, old and new.
    structuralSharing: (before, after) => sharePagesById(before as TaskPages | undefined, after as TaskPages),
  });
  // A task that moved while the pages were loading can be on two of them.
  const tasks = [...new Map(data?.pages.flatMap((p) => p.items).map((t) => [t.id, t])).values()];
  return {
    tasks,
    total: data?.pages[0]?.total ?? 0,
    isLoading,
    error: blockingError(error, data),
    hasMore: hasNextPage,
    more: () => void fetchNextPage(),
    loadingMore: isFetchingNextPage,
  };
}

/**
 * Finds a task among those the lists and the board columns on screen have loaded: the latest version, or undefined. The
 * board has no one list of its tasks; its keys and its selection find them here.
 */
export function useLoadedTask() {
  const client = useQueryClient();
  return useCallback(
    (id: number) => {
      let found: Task | undefined;
      // Only the lists on screen: one left earlier is not fetched again after a change, and keeps old versions.
      for (const query of client.getQueryCache().findAll({ queryKey: keys.allTaskPages, type: "active" }))
        for (const p of (query.state.data as TaskPages | undefined)?.pages ?? [])
          for (const t of p.items) if (t.id === id && (!found || t.version > found.version)) found = t;
      return found;
    },
    [client],
  );
}

export const taskQuery = (id: number) => queryOptions({ queryKey: keys.task(id), queryFn: () => tasksApi.get(id) });
/** With `enabled` false, only what another part of the page asks for. */
export const useTask = (id: number, enabled = true) => useQuery({ ...taskQuery(id), enabled });

export const taskMentionsQuery = (id: number) =>
  queryOptions({ queryKey: keys.mentions(id), queryFn: ({ signal }) => tasksApi.mentions(id, signal) });
export const useTaskMentions = (id: number) => useQuery(taskMentionsQuery(id));

export const useStats = (project?: number | "none") =>
  useQuery({ queryKey: keys.stats(project), queryFn: () => tasksApi.stats(project) });

/** The tasks in the trash, `TRASH_PAGE` at a time: `more` loads the next ones. */
export const useTrashPages = () =>
  usePages(keys.trashPages, (offset, signal) => tasksApi.trash.list(offset, TRASH_PAGE, signal));

/** How many tasks and pages the trash holds, without loading them. */
export const useTrashCount = () =>
  useQuery({
    queryKey: keys.trashCount,
    queryFn: async ({ signal }) => {
      const first = await Promise.all([
        tasksApi.trash.list(0, 1, signal),
        page("/api/trash/pages?limit=1", { signal }),
      ]);
      return first[0].total + first[1].total;
    },
  });

/* ---------------- mutations ---------------- */

export function useSaveTask() {
  const invalidate = useInvalidateAll();
  return useMutation({
    /** `base` is the version being edited (null when creating). */
    mutationFn: ({ base, data }: { base: { id: number; version: number } | null; data: TaskInput }) =>
      base === null ? tasksApi.create(data) : tasksApi.update(base.id, base.version, data),
    onSettled: invalidate,
  });
}

/** Creates a task without waiting for the lists to load again: the next one can be written at once. */
export function useAddTask() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: tasksApi.create,
    onSettled: () => {
      void invalidate();
    },
  });
}

/** Puts a task as the server returned it after a change in the lists on screen; where it goes in them comes after. */
function putInLists(client: QueryClient, task: Task) {
  client.setQueriesData<TaskPages>({ queryKey: keys.allTaskPages, type: "active" }, (list) => {
    if (!list?.pages.some((p) => p.items.some((t) => t.id === task.id))) return list;
    const items = (all: Task[]) => all.map((t) => (t.id === task.id ? task : t));
    return { ...list, pages: list.pages.map((p) => ({ ...p, items: items(p.items) })) };
  });
}

export function useSetTaskStatus() {
  const client = useQueryClient();
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: ({ id, version, change }: { id: number; version: number; change: StatusChange }) =>
      tasksApi.update(id, version, change),
    // The server's answer, not a guess: the row shows it while the lists are fetched again.
    onSuccess: (task) => putInLists(client, task),
    onSettled: invalidate,
  });
}

export function useMoveTask() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: ({ id, place, change }: { id: number; place: Place; change?: StatusChange & { version: number } }) =>
      tasksApi.move(id, place, change),
    onSettled: invalidate,
  });
}

/** Changes the priority or the dates of a task in place; `version` is the one shown when the edit began. */
export function useEditTask() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: ({ id, version, data }: { id: number; version: number; data: TaskEdit }) =>
      tasksApi.update(id, version, data),
    onSettled: invalidate,
  });
}

/** Sets or clears the day a pending task returns by itself to the status it left. */
export function useSetResumeDate() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: ({ id, version, resume_on }: { id: number; version: number; resume_on: string | null }) =>
      tasksApi.update(id, version, { resume_on }),
    onSettled: invalidate,
  });
}

/** Moves a task to the trash; `version` is the one shown when it was asked for it. */
export function useTrashTask() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: ({ id, version }: Pick<Task, "id" | "version">) => tasksApi.remove(id, version),
    onSettled: invalidate,
  });
}

export function useRestoreTask() {
  const invalidate = useInvalidateAll();
  return useMutation({ mutationFn: (id: number) => tasksApi.restore(id), onSettled: invalidate });
}

export function usePurgeTask() {
  const invalidate = useInvalidateAll();
  return useMutation({ mutationFn: (id: number) => tasksApi.trash.purge(id), onSettled: invalidate });
}

export function useEmptyTrash() {
  const invalidate = useInvalidateAll();
  return useMutation({ mutationFn: tasksApi.trash.empty, onSettled: invalidate });
}

/** Changes, trashes or restores several tasks at once. */
export function useBulkTasks() {
  const invalidate = useInvalidateAll();
  const update = useMutation({
    mutationFn: ({ tasks, changes }: { tasks: Pick<Task, "id" | "version">[]; changes: BulkChanges }) =>
      tasksApi.bulk.update(tasks, changes),
    onSettled: invalidate,
  });
  const trash = useMutation({ mutationFn: (tasks: Task[]) => tasksApi.bulk.trash(tasks), onSettled: invalidate });
  const restore = useMutation({ mutationFn: (ids: number[]) => tasksApi.bulk.restore(ids), onSettled: invalidate });
  return { update, trash, restore, busy: update.isPending || trash.isPending || restore.isPending };
}
