import { infiniteQueryOptions, useInfiniteQuery, type QueryKey } from "@tanstack/react-query";
import { useMemo } from "react";
import type { Page } from "./http";
import { blockingError } from "./refresh";

/** The query of `usePages`, to start it before what shows it is there. */
export const pagesQuery = <T extends { id: number }>(
  queryKey: QueryKey,
  fetchPage: (offset: number, signal: AbortSignal) => Promise<Page<T>>,
) =>
  infiniteQueryOptions({
    queryKey,
    queryFn: ({ pageParam, signal }) => fetchPage(pageParam, signal),
    initialPageParam: 0,
    getNextPageParam: (last, pages) => {
      const loaded = pages.reduce((n, p) => n + p.items.length, 0);
      return last.items.length > 0 && loaded < last.total ? loaded : undefined;
    },
  });

/**
 * A list loaded a page at a time with `fetchPage(offset, signal)`: `items` are those loaded so far, `more` loads the
 * next page, `total` is the number the server counts. An item removed while the pages were loading moves the others
 * up, so one can be on two pages: it is shown once.
 */
export function usePages<T extends { id: number }>(
  queryKey: QueryKey,
  fetchPage: (offset: number, signal: AbortSignal) => Promise<Page<T>>,
) {
  const { data, isLoading, error, hasNextPage, fetchNextPage, isFetchingNextPage } = useInfiniteQuery(
    pagesQuery(queryKey, fetchPage),
  );
  // The same array while the pages do not change, so that what is derived from it can be memoized.
  const items = useMemo(
    () => [...new Map(data?.pages.flatMap((p) => p.items).map((item) => [item.id, item])).values()],
    [data],
  );
  return {
    items,
    total: data?.pages.at(-1)?.total ?? 0,
    isLoading,
    error: blockingError(error, data),
    hasMore: hasNextPage,
    more: () => void fetchNextPage(),
    loadingMore: isFetchingNextPage,
  };
}
