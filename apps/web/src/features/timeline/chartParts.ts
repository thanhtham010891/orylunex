import { dayNumber } from "../../shared/lib/dates";
import { formatDayTime, isDone, isMilestone } from "../tasks";
import type { Timeline, TimelineTask } from "./types";

export const DAY = 30; // px per day, at the "days" zoom

/** How wide a day is drawn: days to read the day numbers, weeks or months to see a long plan at once. */
export const ZOOMS = {
  day: { label: "Days", px: DAY },
  week: { label: "Weeks", px: 10 },
  month: { label: "Months", px: 3 },
} as const;
export type Zoom = keyof typeof ZOOMS;
export const ROW = 40; // px per task row
export const BAR = 24; // bar height
export const DIAMOND = 16; // milestone marker size

/** Share of the day at a time of day ("HH:MM"), 0 to 1. */
export function dayFraction(time: string): number {
  const [h = 0, m = 0] = time.split(":").map(Number);
  return (h * 60 + m) / 1440;
}

/** The middle of a row. */
export const midY = (row: number) => row * ROW + ROW / 2;

/** Where things are on the calendar, in pixels from its left edge. */
export interface Geometry {
  /** Day number of the first day shown, and how many days there are. */
  first: number;
  days: number;
  /** Pixels per day. */
  day: number;
  width: number;
  /** The row of each task, by id. */
  row: Map<number, number>;
  centerX: (t: TimelineTask) => number;
  startX: (t: TimelineTask) => number;
  endX: (t: TimelineTask) => number;
}

export function geometryOf(
  tasks: TimelineTask[],
  range: NonNullable<Timeline["range"]>,
  today: number,
  day: number = DAY,
): Geometry {
  let first = dayNumber(range.start) - 2;
  let last = dayNumber(range.end) + 3;
  // Show today if it is near the scheduled range.
  if (today < first && first - today <= 14) first = today - 1;
  if (today > last && today - last <= 14) last = today + 1;
  const days = last - first + 1;
  // A milestone is a point at its time (the middle of its day without one); arrows meet the edges of its diamond.
  // A task begins at its start time (else the start of the day) and ends at its due time (else the end of the day).
  const centerX = (t: TimelineTask) => (dayNumber(t.due) - first + (t.due_time ? dayFraction(t.due_time) : 0.5)) * day;
  return {
    first,
    days,
    day,
    width: days * day,
    row: new Map(tasks.map((t, i) => [t.id, i])),
    centerX,
    startX: (t) =>
      isMilestone(t)
        ? centerX(t) - DIAMOND * 0.7
        : (dayNumber(t.start_date ?? t.due) - first + (t.start_date && t.start_time ? dayFraction(t.start_time) : 0)) *
          day,
    endX: (t) =>
      isMilestone(t)
        ? centerX(t) + DIAMOND * 0.7
        : (dayNumber(t.due) - first + (t.due_time ? dayFraction(t.due_time) : 1)) * day,
  };
}

/** Where to scroll the calendar, `shown` pixels wide, to see today with some of the days before it. */
export const scrollToToday = ({ first, day }: Geometry, today: number, shown: number) =>
  Math.max(0, (today - first) * day - shown / 4);

/**
 * How a task's place on the critical path is shown. "chain": it is on a chain of dependent tasks that sets the
 * end date. "longest": it is critical only because, with no task linked to it, it is the longest one; that says
 * little about the plan, so it gets an outline instead of the red fill.
 */
export type Critical = "chain" | "longest" | null;

/** A dependency arrow: from the blocker's id to the id of the task it blocks. */
export interface Arrow {
  from: number;
  to: number;
}

export function sameArrow(a: Arrow | null, b: Arrow | null): boolean {
  return a !== null && b !== null && a.from === b.from && a.to === b.to;
}

/** Which end of the picked arrow a task is at, if any. */
export function arrowEnd(picked: Arrow | null, id: number): "from" | "to" | null {
  return picked?.from === id ? "from" : picked?.to === id ? "to" : null;
}

/** Diagonal stripes over a pending task's bar: it waits, but still takes time on the plan. */
const PENDING_STRIPES = "bg-[repeating-linear-gradient(135deg,rgb(0_0_0/0.16)_0_4px,transparent_4px_8px)]";

export function barTone(t: TimelineTask, critical: Critical): string {
  if (isDone(t)) return "bg-success-soft text-success border-success/30";
  const stripes = t.status === "pending" ? ` ${PENDING_STRIPES}` : "";
  if (critical === "chain") return `bg-danger text-on-fill border-transparent shadow-sm${stripes}`;
  if (critical === "longest") return `bg-primary text-on-fill border-danger ring-1 ring-danger/50 shadow-sm${stripes}`;
  return `bg-primary text-on-fill border-transparent shadow-sm${stripes}`;
}

/** "Dec 15, 2026, 09:00 – Dec 15, 2026, 11:00" or "Dec 15, 2026, 09:00 – 11:00" on one day. */
export function spanLabel(t: TimelineTask): string {
  const end = t.start_date === t.due && t.start_time && t.due_time ? t.due_time : formatDayTime(t.due, t.due_time);
  return t.start_date ? `${formatDayTime(t.start_date, t.start_time)} – ${end}` : formatDayTime(t.due, t.due_time);
}

/** Where a task was in the baseline, in pixels: from the start of its first day to the end of its due day. */
export function baselineSpan({ first, day }: Geometry, t: TimelineTask): { left: number; width: number } | null {
  if (!t.baseline_due) return null;
  const start = dayNumber(t.baseline_start ?? t.baseline_due) - first;
  return { left: start * day, width: (dayNumber(t.baseline_due) - first + 1 - start) * day };
}

/** ", 2 working days later than the baseline" for a bar's label; nothing when on time or not in the baseline. */
export function slipLabel(t: TimelineTask, working: boolean): string {
  if (!t.slip_days) return "";
  const days = Math.abs(t.slip_days);
  return `, ${days} ${working ? "working " : ""}day${days === 1 ? "" : "s"} ${t.slip_days > 0 ? "later" : "earlier"} than the baseline`;
}

/** Whether some days are off (weekdays or holidays), so durations are working days rather than calendar days. */
export const countsWorkingDays = (data: Pick<Timeline, "working_days" | "holidays">) =>
  data.working_days.length < 7 || data.holidays.length > 0;
