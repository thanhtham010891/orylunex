import type { KeyboardEvent } from "react";
import { isOpen } from "../tasks";
import { type Critical, type Geometry, type Arrow, midY, ROW, sameArrow } from "./chartParts";
import type { TimelineTask } from "./types";
import type { RowRange } from "./useVisibleRows";

/**
 * An arrow from each blocker to the task it blocks, for those that cross the drawn rows. Each arrow is a button: a
 * click or Enter picks it (`onPick`), and the chart then shows which task it joins to which. The picked arrow is drawn
 * last, so it lies over the others, which fade.
 */
export function TimelineArrows({
  tasks,
  geometry,
  critical,
  rows,
  picked,
  onPick,
}: {
  tasks: TimelineTask[];
  geometry: Geometry;
  critical: (t: TimelineTask) => Critical;
  rows: RowRange;
  picked: Arrow | null;
  onPick: (arrow: Arrow) => void;
}) {
  const { row, startX, endX, width } = geometry;
  const arrows = tasks.flatMap((t, toRow) =>
    t.blocked_by.flatMap((b) => {
      const fromRow = row.get(b) ?? -1;
      const from = tasks[fromRow];
      if (!from || Math.max(fromRow, toRow) < rows.from || Math.min(fromRow, toRow) >= rows.to) return [];
      const link = { from: b, to: t.id };
      const on = sameArrow(picked, link);
      const x1 = endX(from);
      const y1 = midY(fromRow);
      const x2 = startX(t);
      const y2 = midY(toRow);
      const bend = Math.max(16, Math.abs(x2 - x1) / 2);
      const d = `M${x1} ${y1} C${x1 + bend} ${y1}, ${x2 - bend} ${y2}, ${x2} ${y2}`;
      // The task starts before its unfinished blocker ends: same rule as the API warnings.
      const conflict = isOpen(t) && isOpen(from) && x2 < x1;
      const tone = on
        ? "stroke-fg"
        : conflict
          ? "stroke-warning"
          : critical(from) === "chain" && critical(t) === "chain"
            ? "stroke-danger"
            : "stroke-muted";
      function onKeyDown(e: KeyboardEvent) {
        if (e.key !== "Enter" && e.key !== " ") return;
        e.preventDefault();
        onPick(link);
      }
      const arrow = (
        <g
          key={`${b}-${t.id}`}
          role="button"
          tabIndex={0}
          aria-label={`Arrow from ${from.title} to ${t.title}`}
          aria-pressed={on}
          data-arrow
          className={`group cursor-pointer outline-none ${picked && !on ? "opacity-25" : ""}`}
          onClick={() => onPick(link)}
          onKeyDown={onKeyDown}
        >
          <title>{`${from.title} → ${t.title}`}</title>
          <path
            data-conflict={conflict || undefined}
            d={d}
            fill="none"
            className={`${tone} group-hover:stroke-fg group-focus-visible:stroke-fg`}
            strokeWidth={on ? 2.5 : 1.5}
            strokeDasharray={conflict && !on ? "4 3" : undefined}
            markerEnd={on ? "url(#timeline-arrow-picked)" : "url(#timeline-arrow)"}
          />
          {/* A wider line nobody sees, so the arrow is easy to hit. */}
          <path d={d} fill="none" stroke="transparent" strokeWidth="12" pointerEvents="stroke" />
        </g>
      );
      return [{ on, arrow }];
    }),
  );
  return (
    <svg
      aria-label="Dependencies"
      className="pointer-events-none absolute inset-0 z-[1]"
      width={width}
      height={tasks.length * ROW}
    >
      <defs>
        <marker id="timeline-arrow" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="6" markerHeight="6" orient="auto">
          <path d="M0 0L8 4L0 8z" className="fill-muted" />
        </marker>
        <marker
          id="timeline-arrow-picked"
          viewBox="0 0 8 8"
          refX="7"
          refY="4"
          markerWidth="5"
          markerHeight="5"
          orient="auto"
        >
          <path d="M0 0L8 4L0 8z" className="fill-fg" />
        </marker>
      </defs>
      {/* One list, so React moves the picked arrow instead of drawing it again (it would lose the focus). */}
      {[...arrows.filter((a) => !a.on), ...arrows.filter((a) => a.on)].map((a) => a.arrow)}
    </svg>
  );
}
