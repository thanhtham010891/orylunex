import { type RefObject, useLayoutEffect, useState } from "react";
import { ROW } from "./chartParts";

/** Rows drawn beyond each edge of the window, and how many are added at a time while scrolling. */
const MARGIN = 10;
const STEP = 10;

/** The rows `from` (included) to `to` (excluded). */
export interface RowRange {
  from: number;
  to: number;
}

/** The rows near the window, for rows whose first one is `top` pixels below the window's upper edge. */
export function rowsNear(top: number, windowHeight: number, count: number): RowRange {
  const first = Math.floor(-top / ROW) - MARGIN;
  const last = Math.ceil((windowHeight - top) / ROW) + MARGIN;
  const within = (row: number) => Math.min(Math.max(row, 0), count);
  return { from: within(Math.floor(first / STEP) * STEP), to: within(Math.ceil(last / STEP) * STEP) };
}

/**
 * The rows of `ref` (a column of `count` rows of one height) that are near the window, followed while the page
 * scrolls. Only these are drawn: the timeline is not paged, and drawing 5,000 rows took 13 s on a slow machine.
 */
export function useVisibleRows(ref: RefObject<HTMLElement | null>, count: number): RowRange {
  const [range, setRange] = useState(() => rowsNear(0, window.innerHeight, count));

  useLayoutEffect(() => {
    function follow() {
      if (!ref.current) return;
      const next = rowsNear(ref.current.getBoundingClientRect().top, window.innerHeight, count);
      setRange((now) => (now.from === next.from && now.to === next.to ? now : next));
    }
    follow();
    window.addEventListener("scroll", follow, { passive: true });
    window.addEventListener("resize", follow);
    // Something above the rows opened or closed: they moved without a scroll.
    const page = new ResizeObserver(follow);
    page.observe(document.body);
    return () => {
      window.removeEventListener("scroll", follow);
      window.removeEventListener("resize", follow);
      page.disconnect();
    };
  }, [ref, count]);

  return range;
}
