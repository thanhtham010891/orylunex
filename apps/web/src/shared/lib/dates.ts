/** Days since 1970-01-01 for a YYYY-MM-DD string (timezone independent). */
export function dayNumber(iso: string): number {
  const [y = 1970, m = 1, d = 1] = iso.split("-").map(Number);
  return Math.round(Date.UTC(y, m - 1, d) / 86_400_000);
}

export function fromDayNumber(n: number): string {
  return new Date(n * 86_400_000).toISOString().slice(0, 10);
}

/** Weekday of a YYYY-MM-DD string: 0 Monday, 6 Sunday. */
export function weekday(iso: string): number {
  // 1970-01-01 was a Thursday.
  return (dayNumber(iso) + 3) % 7;
}

/**
 * The dates offered with one click beside a date field: today, tomorrow and the first day of next week (`weekStart`:
 * 0 Monday, 6 Sunday). Next week is left out when it is tomorrow.
 */
export function quickDates(today: string, weekStart: number): { label: string; date: string }[] {
  const n = dayNumber(today);
  const nextWeek = n + 7 - ((weekday(today) - weekStart + 7) % 7);
  const dates = [
    { label: "Today", date: today },
    { label: "Tomorrow", date: fromDayNumber(n + 1) },
  ];
  if (nextWeek > n + 1) dates.push({ label: "Next week", date: fromDayNumber(nextWeek) });
  return dates;
}
