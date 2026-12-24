import { dayNumber } from "../../shared/lib/dates";
import { browserTimeZone, knownTimeZone } from "../../shared/lib/orgDate";
import type { ActivityEvent } from "./types";

/** An event, and how many identical ones came right before it (`times` 1: none). */
export interface RepeatedEvent {
  event: ActivityEvent;
  times: number;
}

/** Events in a row on one task by one actor, shown under one heading; or one comment, question or answer. */
export interface FeedRun {
  key: number;
  task: ActivityEvent["task"];
  events: RepeatedEvent[];
}

/** The runs of one day (YYYY-MM-DD in the browser's time zone, like the times shown). */
export interface FeedDay {
  day: string;
  runs: FeedRun[];
}

/** Who made an event: a person or an agent, else the scheduler or an assistant without a name. */
const madeBy = (e: ActivityEvent) => (e.actor ? `actor ${e.actor.id}` : e.via);

const hasText = (e: ActivityEvent) => e.type === "commented" || e.type === "asked" || e.type === "answered";

/**
 * What makes two events identical: the same change, read alike. A description's lengths differ from one edit to the
 * next but read the same ("Updated the description"); a comment, a question or an answer is never the same as another.
 */
function sameness(e: ActivityEvent): string | null {
  if (hasText(e)) return null;
  if (e.type !== "updated") return `${e.type} ${JSON.stringify(e.changes)}`;
  const { description, ...rest } = e.changes;
  return `updated ${JSON.stringify(rest)} ${description ? String(description.to > 0) : ""}`;
}

/**
 * The feed, newest first, by day: in a day, the events in a row on one task by one actor are one run, and identical
 * events in a row are one, counted. One with a text is a run of its own: several long texts under one heading read as
 * one.
 */
export function feedDays(events: ActivityEvent[], timeZone = browserTimeZone()): FeedDay[] {
  const days: FeedDay[] = [];
  // One formatter for every event ("en-CA" writes YYYY-MM-DD): making one is far dearer than using it.
  const dayOf = new Intl.DateTimeFormat("en-CA", { timeZone: knownTimeZone(timeZone) });
  for (const event of events) {
    const day = dayOf.format(new Date(event.created_at));
    let current = days.at(-1);
    if (current?.day !== day) days.push((current = { day, runs: [] }));
    let run = current.runs.at(-1);
    const last = run?.events.at(-1);
    if (
      !run ||
      !last ||
      run.task.id !== event.task.id ||
      madeBy(last.event) !== madeBy(event) ||
      hasText(event) ||
      hasText(last.event)
    ) {
      current.runs.push((run = { key: event.id, task: event.task, events: [] }));
    }
    const same = sameness(event);
    const previous = run.events.at(-1);
    if (previous && same !== null && same === sameness(previous.event)) previous.times += 1;
    else run.events.push({ event, times: 1 });
  }
  return days;
}

/** How a day of the feed is headed: Today, Yesterday, or its date ("Mon, Dec 14"; the year when not this one). */
export function dayHeading(day: string, today: string): string {
  const ago = dayNumber(today) - dayNumber(day);
  if (ago === 0) return "Today";
  if (ago === 1) return "Yesterday";
  const [y = 1970, m = 1, d = 1] = day.split("-").map(Number);
  return new Date(y, m - 1, d).toLocaleDateString(undefined, {
    weekday: "short",
    month: "short",
    day: "numeric",
    year: day.slice(0, 4) === today.slice(0, 4) ? undefined : "numeric",
  });
}
