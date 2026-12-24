import { dayNumber } from "./dates";
import { dateIn, knownTimeZone, orgTimeZone, orgTodayIso } from "./orgDate";

export function parseDay(iso: string): Date {
  const [y = 0, m = 1, d = 1] = iso.split("-").map(Number);
  return new Date(y, m - 1, d);
}

export function formatDay(iso: string): string {
  return parseDay(iso).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
}

/** The org's date of an instant, e.g. "Dec 10, 2026". */
export function formatOrgDay(iso: string): string {
  return formatDay(dateIn(orgTimeZone(), new Date(iso)));
}

/** Time of day of an instant (e.g. "08:00"), in `timeZone`: the browser's when null, left out or unknown to it. */
export function formatTime(iso: string, timeZone?: string | null): string {
  return new Date(iso).toLocaleTimeString(undefined, {
    hour: "2-digit",
    minute: "2-digit",
    timeZone: knownTimeZone(timeZone),
  });
}

/** Date and time of an instant, in `timeZone`: the browser's when null, left out or unknown to it. */
export function formatDateTime(iso: string | null | undefined, timeZone?: string | null): string {
  return iso
    ? new Date(iso).toLocaleString(undefined, {
        dateStyle: "medium",
        timeStyle: "short",
        timeZone: knownTimeZone(timeZone),
      })
    : "—";
}

/** Whole days from the org's today to a YYYY-MM-DD date (negative when past). */
export function daysUntil(iso: string): number {
  return dayNumber(iso) - dayNumber(orgTodayIso());
}

/** Split "a, B ,a" into ["a", "b"]: trimmed, lowercased, unique, sorted (same rules as the API). */
export function parseTags(text: string): string[] {
  return [
    ...new Set(
      text
        .split(",")
        .map((t) => t.trim().toLowerCase().normalize("NFC"))
        .filter(Boolean),
    ),
  ].sort();
}

/** A space or `#`, or only digits (`#12` names task 12). */
export const INVALID_TAG = /[\s#]|^[0-9]+$/;

export function formatBytes(bytes: number): string {
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(bytes < 10 * 1024 ? 1 : 0)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1).replace(/\.0$/, "")} MB`;
}

export function plural(n: number, word: string): string {
  return `${n} ${word}${n === 1 ? "" : "s"}`;
}
