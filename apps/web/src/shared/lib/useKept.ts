import { useState } from "react";

/** Something on screen that waited for an answer. `gone`: it no longer waits. */
export interface Kept<T> {
  item: T;
  gone: boolean;
}

/** All that waited since the page was opened, each where it was first shown and the new ones last, so that none ever comes
 * under a pointer that was about to answer another. */
export function useKept<T extends { id: number }>(waiting: T[] = []): Kept<T>[] {
  const [seen, setSeen] = useState<T[]>([]);
  const fresh = waiting.filter((p) => !seen.some((s) => s.id === p.id));
  const all = fresh.length ? [...seen, ...fresh] : seen;
  if (fresh.length) setSeen(all);
  return all.map((p) => {
    const now = waiting.find((w) => w.id === p.id);
    return { item: now ?? p, gone: !now };
  });
}
