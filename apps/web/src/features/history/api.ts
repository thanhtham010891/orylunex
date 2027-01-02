import { type InfiniteData, type QueryKey, useInfiniteQuery, useMutation, useQueryClient } from "@tanstack/react-query";
import { type Page, json, page, qs, send } from "../../shared/api/http";
import { keys } from "../../shared/api/keys";
import { blockingError } from "../../shared/api/refresh";
import { pagesQuery, usePages } from "../../shared/api/usePages";
import type { ActivityEvent, ActivityFilters, HistoryPart, TaskEvent } from "./types";

export const historyApi = {
  list: (
    taskId: number,
    query: { limit?: number; offset?: number; part?: Exclude<HistoryPart, "all"> } = {},
    signal?: AbortSignal,
  ) => page<TaskEvent>(`/api/tasks/${taskId}/history${qs(query)}`, { signal }),
  comment: (taskId: number, body: string) => json<TaskEvent>(`/api/tasks/${taskId}/comments`, send("POST", { body })),
  /** The events of every task older than the event `before`, or newer than the event `after`, newest first. */
  activity: (
    filters: ActivityFilters,
    { before, after, limit }: { before?: number; after?: number; limit: number },
    signal?: AbortSignal,
  ) => json<ActivityEvent[]>(`/api/activity${qs({ ...filters, before, after, limit })}`, { signal }),
};

/** Comments on a task; done once the activity shows the new comment. */
export function useAddComment(taskId: number) {
  const client = useQueryClient();
  return useMutation({
    mutationFn: (body: string) => historyApi.comment(taskId, body),
    onSettled: () => client.invalidateQueries({ queryKey: keys.history(taskId) }),
  });
}

const HISTORY_PAGE = 20;

type TaskHistory = [queryKey: QueryKey, fetchPage: (offset: number, signal: AbortSignal) => Promise<Page<TaskEvent>>];
const taskHistory = (taskId: number, part: HistoryPart): TaskHistory => [
  keys.history(taskId, part),
  (offset, signal) =>
    historyApi.list(
      taskId,
      { limit: HISTORY_PAGE, offset: offset || undefined, part: part === "all" ? undefined : part },
      signal,
    ),
];

/** A part of a task's history, newest first, loaded page by page. */
export const useTaskHistory = (taskId: number, part: HistoryPart) => usePages(...taskHistory(taskId, part));
export const taskHistoryQuery = (taskId: number, part: HistoryPart) => pagesQuery(...taskHistory(taskId, part));

const FEED_PAGE = 30;

type Feed = InfiniteData<ActivityEvent[], number | undefined>;

/**
 * The events of every task, newest first, a page at a time; the server does not count them. `catchUp` adds what came
 * since the newest event shown, without loading again the pages already shown.
 */
export function useActivityFeed(filters: ActivityFilters) {
  const client = useQueryClient();
  const queryKey = keys.activity(filters);
  const { data, isLoading, error, hasNextPage, fetchNextPage, isFetchingNextPage } = useInfiniteQuery({
    queryKey,
    queryFn: ({ pageParam, signal }) => historyApi.activity(filters, { before: pageParam, limit: FEED_PAGE }, signal),
    initialPageParam: undefined as number | undefined,
    // A full page may have older events after it: the next one starts before its last. The first page grows when new
    // events are added on top.
    getNextPageParam: (last) => (last.length >= FEED_PAGE ? last.at(-1)?.id : undefined),
    // What changed comes through `catchUp`: loading every shown page again would cost one request each.
    refetchOnWindowFocus: false,
  });

  async function catchUp() {
    const newest = client.getQueryData<Feed>(queryKey)?.pages[0]?.[0]?.id;
    if (newest === undefined) return client.invalidateQueries({ queryKey });
    const newer = await historyApi.activity(filters, { after: newest, limit: FEED_PAGE });
    // As many as a page: there may be more between them and the events shown, so start again from the newest.
    if (newer.length >= FEED_PAGE) return client.resetQueries({ queryKey });
    if (newer.length === 0) return;
    client.setQueryData<Feed>(
      queryKey,
      (feed) => feed && { ...feed, pages: [[...newer, ...(feed.pages[0] ?? [])], ...feed.pages.slice(1)] },
    );
  }

  return {
    // An event is shown once, even if it was added on top and then loaded again with a page.
    items: [...new Map(data?.pages.flat().map((event) => [event.id, event])).values()],
    isLoading,
    error: blockingError(error, data),
    hasMore: hasNextPage,
    // Not in place of a refetch of the pages shown: that would keep them as they were.
    more: () => void fetchNextPage({ cancelRefetch: false }),
    loadingMore: isFetchingNextPage,
    catchUp,
  };
}
