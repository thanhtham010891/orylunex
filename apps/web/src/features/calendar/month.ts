import { dayNumber, fromDayNumber } from "../../shared/lib/dates";

/** A month as "YYYY-MM". */
export type Month = string;

export interface CalendarDay {
  iso: string;
  /** Day of the month. */
  day: number;
  /** 0 Monday … 6 Sunday, like the API. */
  weekday: number;
  /** In the month shown, not one of the days before or after it that fill its weeks. */
  inMonth: boolean;
}

const MONTH = /^(\d{4})-(0[1-9]|1[0-2])$/;

/** The month of the URL's `month`, or `fallback` when it is missing or not a month between 2000 and 2100. */
export function parseMonth(value: string | null, fallback: Month): Month {
  const match = value ? MONTH.exec(value) : null;
  return match && Number(match[1]) >= 2000 && Number(match[1]) <= 2100 ? (value ?? fallback) : fallback;
}

export function addMonths(month: Month, count: number): Month {
  const [y = 2000, m = 1] = month.split("-").map(Number);
  const index = y * 12 + (m - 1) + count;
  return `${Math.floor(index / 12)}-${String((index % 12) + 1).padStart(2, "0")}`;
}

const weekdayOf = (day: number) => (((day + 3) % 7) + 7) % 7; // day 0, 1970-01-01, was a Thursday (3)

/** The weeks that hold `month`, each starting on `weekStart` (0 Monday, 6 Sunday): 4 to 6 rows of 7 days. */
export function monthGrid(month: Month, weekStart: number): CalendarDay[] {
  const first = dayNumber(`${month}-01`);
  const last = dayNumber(`${addMonths(month, 1)}-01`) - 1;
  const start = first - ((weekdayOf(first) - weekStart + 7) % 7);
  const end = last + ((weekStart + 6 - weekdayOf(last) + 7) % 7);
  return Array.from({ length: end - start + 1 }, (_, i) => {
    const iso = fromDayNumber(start + i);
    return { iso, day: Number(iso.slice(8)), weekday: weekdayOf(start + i), inMonth: iso.startsWith(month) };
  });
}

/** The holidays from `from` to `to`, yearly ones on each of their years (29 February in leap years only): date -> name. */
export function holidaysBetween(
  holidays: { date: string; name: string; yearly: boolean }[],
  from: string,
  to: string,
): Map<string, string> {
  const found = new Map<string, string>();
  const years = Array.from({ length: Number(to.slice(0, 4)) - Number(from.slice(0, 4)) + 1 }, (_, i) =>
    String(Number(from.slice(0, 4)) + i),
  );
  for (const h of holidays) {
    const dates = h.yearly ? years.map((y) => `${y}${h.date.slice(4)}`) : [h.date];
    for (const date of dates)
      // A 29 February of a year without one is no day: it comes back from the day numbers as 1 March.
      if (date >= from && date <= to && fromDayNumber(dayNumber(date)) === date) found.set(date, h.name);
  }
  return found;
}

/** The dates of a task moved to be due on `to`: its start moves by as many days, so it keeps its length. */
export function movedDates(task: { due: string; start_date: string | null }, to: string) {
  const days = dayNumber(to) - dayNumber(task.due);
  return { due: to, start_date: task.start_date && fromDayNumber(dayNumber(task.start_date) + days) };
}
