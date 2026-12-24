/**
 * The org's date: "today" is the current date in the org's time zone, not the
 * browser's. The zone comes from the org's settings (features/settings sets it once they are loaded); until
 * then the browser's zone is used.
 */
let zone: string | null = null;
let weekStart = 0;
let workingDays: number[] = [0, 1, 2, 3, 4, 5, 6];

export function browserTimeZone(): string {
  return Intl.DateTimeFormat().resolvedOptions().timeZone;
}

/**
 * `timeZone` if the browser knows it, else undefined (the browser's zone). The server's list of zones is not the
 * browser's: an unknown one must not make Intl throw and a whole page fail.
 */
export function knownTimeZone(timeZone: string | null | undefined): string | undefined {
  if (!timeZone) return undefined;
  try {
    new Intl.DateTimeFormat(undefined, { timeZone });
    return timeZone;
  } catch {
    return undefined;
  }
}

export function setOrgPrefs(prefs: { timezone: string; week_start: number; working_days: number[] }): void {
  zone = knownTimeZone(prefs.timezone) ?? null;
  weekStart = prefs.week_start;
  workingDays = prefs.working_days;
}

/** The org's IANA time zone (the browser's until the settings are loaded). */
export function orgTimeZone(): string {
  return zone ?? browserTimeZone();
}

/** First day of the week: 0 Monday, 6 Sunday. */
export function orgWeekStart(): number {
  return weekStart;
}

/** The clock, in milliseconds: to compare with what another window of this browser wrote. */
export const nowMs = (): number => Date.now();

/** The weekdays the org works, sorted: 0 Monday, 6 Sunday. Every day until the org chooses. */
export function orgWorkingDays(): number[] {
  return workingDays;
}

/** YYYY-MM-DD of an instant in a time zone. */
export function dateIn(timeZone: string, at: Date = new Date()): string {
  const parts = new Intl.DateTimeFormat("en-US", {
    timeZone: knownTimeZone(timeZone),
    year: "numeric",
    month: "2-digit",
    day: "2-digit",
  }).formatToParts(at);
  const part = (type: string) => parts.find((p) => p.type === type)?.value ?? "";
  return `${part("year")}-${part("month")}-${part("day")}`;
}

/** Today in the org's time zone, as YYYY-MM-DD. */
export function orgTodayIso(): string {
  return dateIn(orgTimeZone());
}

/** HH:MM of an instant in a time zone. */
export function timeIn(timeZone: string, at: Date = new Date()): string {
  const parts = new Intl.DateTimeFormat("en-GB", {
    timeZone: knownTimeZone(timeZone),
    hour: "2-digit",
    minute: "2-digit",
    hourCycle: "h23",
  }).formatToParts(at);
  const part = (type: string) => parts.find((p) => p.type === type)?.value ?? "00";
  return `${part("hour")}:${part("minute")}`;
}

/** The time of day in the org's time zone, as HH:MM. */
export function orgNowTime(): string {
  return timeIn(orgTimeZone());
}

/** Every IANA zone the browser knows, with the browser's own and `current`, sorted. */
export function timeZoneOptions(current?: string): string[] {
  const zones = typeof Intl.supportedValuesOf === "function" ? Intl.supportedValuesOf("timeZone") : [];
  return [...new Set([browserTimeZone(), ...(current ? [current] : []), ...zones])].sort();
}
