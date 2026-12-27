import { useState } from "react";
import type { Proposal } from "./types";

/** A proposal on screen. `gone`: it no longer waits. */
export interface Kept {
  proposal: Proposal;
  gone: boolean;
}

/** All that waited since the page was opened, each where it was first shown and the new ones last, so that none ever comes
 * under a pointer that was about to answer another. */
export function useKept(waiting: Proposal[] = []): Kept[] {
  const [seen, setSeen] = useState<Proposal[]>([]);
  const fresh = waiting.filter((p) => !seen.some((s) => s.id === p.id));
  const all = fresh.length ? [...seen, ...fresh] : seen;
  if (fresh.length) setSeen(all);
  return all.map((p) => {
    const now = waiting.find((w) => w.id === p.id);
    return { proposal: now ?? p, gone: !now };
  });
}
