import { memo, useEffect, useLayoutEffect, useMemo, useRef, useState } from "react";
import { Link } from "react-router";
import { dayNumber } from "../../shared/lib/dates";
import { orgTodayIso } from "../../shared/lib/orgDate";
import { formatDayTime, isDone, isMilestone } from "../tasks";
import {
  type Arrow,
  arrowEnd,
  BAR,
  barTone,
  baselineSpan,
  countsWorkingDays,
  DIAMOND,
  geometryOf,
  midY,
  ROW,
  sameArrow,
  scrollToToday,
  slipLabel,
  spanLabel,
  type Critical,
  type Zoom,
  ZOOMS,
} from "./chartParts";
import { TimelineArrows } from "./TimelineArrows";
import { TimelineBackdrop, TimelineDays } from "./TimelineDays";
import { TimelineNames } from "./TimelineNames";
import type { Timeline, TimelineTask } from "./types";
import { useVisibleRows } from "./useVisibleRows";

/**
 * Gantt chart: one row per scheduled task, dependency arrows, the org's days off (weekdays and holidays) and today.
 * Only the rows near the window are drawn; the chart keeps its full height, so the page scrolls as if all were.
 * Memoized: a refetch that returns the same data rendered 500 tasks again, about 250 ms
 * (TimelineChart.profile.test.tsx).
 */
export const TimelineChart = memo(function TimelineChart({
  data,
  range,
  zoom = "day",
}: {
  data: Timeline;
  range: NonNullable<Timeline["range"]>;
  zoom?: Zoom;
}) {
  const today = dayNumber(orgTodayIso());
  const body = useRef<HTMLDivElement>(null);
  const rows = useVisibleRows(body, data.tasks.length);
  const shown = data.tasks.slice(rows.from, rows.to);
  // Memoized: scrolling renders the chart again, and these read every task and every day.
  const px = ZOOMS[zoom].px;
  const geometry = useMemo(() => geometryOf(data.tasks, range, today, px), [data.tasks, range, today, px]);
  const linked = useMemo(
    () => new Set(data.tasks.flatMap((t) => (t.blocked_by.length ? [t.id, ...t.blocked_by] : []))),
    [data.tasks],
  );
  const { width, centerX, startX, endX } = geometry;

  const calendar = useRef<HTMLDivElement>(null);
  function showToday() {
    if (calendar.current) calendar.current.scrollLeft = scrollToToday(geometry, today, calendar.current.clientWidth);
  }
  // Opens at today, or at the end nearest to it; later the calendar stays where the user scrolled it.
  const opened = useRef(false);
  useLayoutEffect(() => {
    if (opened.current || !calendar.current) return;
    opened.current = true;
    calendar.current.scrollLeft = scrollToToday(geometry, today, calendar.current.clientWidth);
  }, [geometry, today]);
  const hasToday = today >= geometry.first && today < geometry.first + geometry.days;

  const working = countsWorkingDays(data);
  const critical = (t: TimelineTask): Critical => (!t.critical ? null : linked.has(t.id) ? "chain" : "longest");

  // The arrow the user picked, to see which task it joins to which. Gone when a refetch removed its dependency.
  const [pick, setPick] = useState<Arrow | null>(null);
  const picked =
    pick && geometry.row.has(pick.from) && data.tasks.find((t) => t.id === pick.to)?.blocked_by.includes(pick.from)
      ? pick
      : null;
  const pickedTitles = picked
    ? [picked.from, picked.to].map((id) => data.tasks[geometry.row.get(id) ?? -1]?.title)
    : [];
  useEffect(() => {
    if (!picked) return;
    // Any click outside an arrow, or Escape, lets it go.
    function onPointerDown(e: PointerEvent) {
      if (!(e.target instanceof Element && e.target.closest("[data-arrow]"))) setPick(null);
    }
    function onKeyDown(e: KeyboardEvent) {
      if (e.key === "Escape") setPick(null);
    }
    document.addEventListener("pointerdown", onPointerDown);
    document.addEventListener("keydown", onKeyDown);
    return () => {
      document.removeEventListener("pointerdown", onPointerDown);
      document.removeEventListener("keydown", onKeyDown);
    };
  }, [picked]);
  /** The ring round each end of the picked arrow, or the fading of every other bar. */
  const pickTone = (t: TimelineTask) =>
    arrowEnd(picked, t.id) ? "ring-2 ring-fg ring-offset-2 ring-offset-surface" : picked ? "opacity-40" : "";

  return (
    <div className="card flex overflow-hidden" data-testid="timeline-chart">
      <p role="status" className="sr-only">
        {picked ? `${pickedTitles[0]} to ${pickedTitles[1]}` : ""}
      </p>
      <TimelineNames
        data={data}
        critical={critical}
        rows={rows}
        picked={picked}
        onToday={hasToday ? showToday : null}
      />

      {/* Calendar */}
      <div ref={calendar} className="min-w-0 flex-1 overflow-x-auto">
        {/* At least as wide as its frame, so the rows of a short plan reach the edge of a wide screen. */}
        <div className="relative min-w-full" style={{ width }}>
          <TimelineDays data={data} geometry={geometry} today={today} />

          <div ref={body} className="relative" style={{ height: data.tasks.length * ROW }}>
            <TimelineBackdrop data={data} geometry={geometry} today={today} />
            {shown.map((t, k) => (
              <div
                key={t.id}
                aria-hidden="true"
                className="absolute inset-x-0 border-b border-line/60"
                style={{ top: (rows.from + k) * ROW, height: ROW }}
              />
            ))}
            <TimelineArrows
              tasks={data.tasks}
              geometry={geometry}
              critical={critical}
              rows={rows}
              picked={picked}
              onPick={(arrow) => setPick((now) => (sameArrow(now, arrow) ? null : arrow))}
            />

            {/* where each task was in the baseline: a thin line under its bar */}
            {shown.map((t, k) => {
              const kept = baselineSpan(geometry, t);
              if (!kept) return null;
              return (
                <div
                  key={`baseline-${t.id}`}
                  aria-hidden="true"
                  data-baseline-id={t.id}
                  className="absolute z-[2] rounded-full bg-muted/60"
                  style={{
                    left: kept.left + 2,
                    width: Math.max(kept.width - 4, 6),
                    top: (rows.from + k) * ROW + (ROW + BAR) / 2 + 2,
                    height: 3,
                  }}
                />
              );
            })}

            {/* bars */}
            {shown.map((t, k) => {
              const i = rows.from + k;
              if (isMilestone(t)) {
                const label = `Milestone ${t.title}: ${formatDayTime(t.due, t.due_time)}${t.critical ? ", critical" : ""}${isDone(t) ? ", reached" : ""}${slipLabel(t, working)}`;
                return (
                  <Link
                    key={t.id}
                    to={`/tasks/${t.id}`}
                    aria-label={label}
                    title={label}
                    data-bar-id={t.id}
                    data-milestone
                    data-picked={arrowEnd(picked, t.id) ?? undefined}
                    className={`absolute z-[3] rotate-45 rounded-[3px] border transition hover:brightness-110 ${barTone(t, critical(t))} ${pickTone(t)}`}
                    style={{
                      left: centerX(t) - DIAMOND / 2,
                      top: midY(i) - DIAMOND / 2,
                      width: DIAMOND,
                      height: DIAMOND,
                    }}
                  />
                );
              }
              // A gap of 2px at each end; a task of a few hours still gets a visible bar, centered on its span.
              const span = endX(t) - startX(t);
              const barWidth = Math.max(span - 4, 6);
              const left = startX(t) + (span - barWidth) / 2;
              const criticalLabel =
                critical(t) === "chain" ? ", critical" : critical(t) === "longest" ? ", longest task" : "";
              const label = `${t.title}: ${spanLabel(t)}${criticalLabel}${isDone(t) ? ", done" : t.status === "pending" ? ", pending" : ""}${slipLabel(t, working)}`;
              return (
                <Link
                  key={t.id}
                  to={`/tasks/${t.id}`}
                  aria-label={label}
                  title={label}
                  data-bar-id={t.id}
                  data-picked={arrowEnd(picked, t.id) ?? undefined}
                  className={`absolute z-[3] flex items-center overflow-hidden border text-[11px] font-medium whitespace-nowrap transition hover:brightness-110 ${barWidth < 16 ? "rounded-sm" : "rounded-md px-2"} ${barTone(t, critical(t))} ${pickTone(t)}`}
                  style={{ left, width: barWidth, top: i * ROW + (ROW - BAR) / 2, height: BAR }}
                >
                  {barWidth > 60 && <span className="truncate">{t.title}</span>}
                </Link>
              );
            })}
          </div>
        </div>
      </div>
    </div>
  );
});
