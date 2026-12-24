import { type InfiniteData, replaceEqualDeep } from "@tanstack/react-query";
import type { Page } from "../api/http";

/**
 * `structuralSharing` of a paged list: an item that did not change keeps its object even when it moved, so its
 * memoized row is not rendered again. TanStack Query's own sharing compares by position: finishing one task moves
 * it, and every row after it became new.
 */
export function sharePagesById<T extends { id: number }>(
  before: InfiniteData<Page<T>, number> | undefined,
  after: InfiniteData<Page<T>, number>,
): InfiniteData<Page<T>, number> {
  if (!before) return after;
  const known = new Map(before.pages.flatMap((page) => page.items).map((item) => [item.id, item]));
  const pages = after.pages.map((page, i) => {
    const items = page.items.map((item) => {
      const old = known.get(item.id);
      return old ? replaceEqualDeep(old, item) : item;
    });
    const same = before.pages[i];
    const unchanged =
      same?.total === page.total && same.items.length === items.length && same.items.every((t, k) => t === items[k]);
    return unchanged ? same : { ...page, items };
  });
  const unchanged = pages.length === before.pages.length && pages.every((page, i) => page === before.pages[i]);
  return unchanged ? before : { ...after, pages };
}
