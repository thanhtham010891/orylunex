import { dayNumber } from "../../shared/lib/dates";
import { browserTimeZone, knownTimeZone } from "../../shared/lib/orgDate";
import { type ActivityEvent, isNote, isSaid } from "./types";

/** An event, and how many identical ones came right before it (`times` 1: none). */
export interface RepeatedEvent {
  event: ActivityEvent;
  times: number;
}

/** What happened to one task in a day, newest first. `shown`: at once. `rest`: the older ones, and the notes agents wrote
 * for themselves. */
export interface FeedGroup {
  task: ActivityEvent["task"];
  shown: RepeatedEvent[];
  rest: RepeatedEvent[];
}

/** When it is shown to have happened: its last event, but for notes, which are folded. */
export const timeOf = ({ shown, rest }: FeedGroup): string => (shown[0] ?? rest[0])?.event.created_at ?? "";

/** The tasks of one day (YYYY-MM-DD in the browser's time zone, like the times shown), by `timeOf`, the last first. */
export interface FeedDay {
  day: string;
  groups: FeedGroup[];
}

const AT_ONCE = 3;

/** Who made an event: a person or an agent, else the scheduler or an assistant without a name. */
const madeBy = (e: ActivityEvent) => (e.actor ? `actor ${e.actor.id}` : e.via);

/**
 * What makes two events identical: the same change by the same one, read alike. A description's lengths differ from one
 * edit to the next but read the same ("changed the description"); what was said is never the same as another.
 */
function sameness(e: ActivityEvent): string | null {
  if (isSaid(e)) return null;
  if (e.type !== "updated") return `${madeBy(e)} ${e.type} ${JSON.stringify(e.changes)}`;
  const { description, ...rest } = e.changes;
  return `${madeBy(e)} updated ${JSON.stringify(rest)} ${description ? String(description.to > 0) : ""}`;
}

function grouped(all: ActivityEvent[]): RepeatedEvent[] {
  const events: RepeatedEvent[] = [];
  for (const event of all) {
    const last = events.at(-1);
    const same = sameness(event);
    if (last && same !== null && same === sameness(last.event)) last.times += 1;
    else events.push({ event, times: 1 });
  }
  return events;
}

/** The feed, newest first, by day, and in a day by task: what older pages bring of it goes below what is shown, or is
 * only counted. */
export function feedDays(events: ActivityEvent[], timeZone = browserTimeZone()): FeedDay[] {
  const days = new Map<string, Map<number, ActivityEvent[]>>();
  // One formatter for every event ("en-CA" writes YYYY-MM-DD): making one is far dearer than using it.
  const dayOf = new Intl.DateTimeFormat("en-CA", { timeZone: knownTimeZone(timeZone) });
  for (const event of events) {
    const day = dayOf.format(new Date(event.created_at));
    const tasks = days.get(day) ?? new Map<number, ActivityEvent[]>();
    days.set(day, tasks.set(event.task.id, [...(tasks.get(event.task.id) ?? []), event]));
  }
  return [...days].map(([day, tasks]) => ({
    day,
    groups: [...tasks.values()]
      .flatMap((of) => {
        const [first] = of;
        if (!first) return [];
        const all = grouped(of);
        const said = all.filter(({ event }) => !isNote(event));
        // One line to open in place of one line saves nothing.
        const shown = said.slice(0, all.length === AT_ONCE + 1 && said.length === all.length ? AT_ONCE + 1 : AT_ONCE);
        return [{ task: first.task, shown, rest: all.filter((e) => !shown.includes(e)) }];
      })
      .sort((a, b) => timeOf(b).localeCompare(timeOf(a))),
  }));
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
