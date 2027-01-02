import type { LogLine } from "./types";

/** A session in the log, from its start to its end, as far as its lines are read. */
export interface LogSession {
  kind: "session";
  place: number;
  at: number;
  who: string;
  task?: number;
  lines: LogLine[];
  /** How it ended; none while it goes on. */
  end?: LogLine;
  /** What went wrong, if anything did. */
  bad?: LogLine;
}
export type LogEntry = LogSession | { kind: "line"; place: number; at: number; line: LogLine };

const BEGINS = new Set(["starts", "commits what is left"]);
const ENDS = /^(?:ended\b|committed$|was cut off$)/;

/** The lines of a run with those of each session together, the newest first. What a person did is not a session, though
 * it "starts" too: it has no step and no end. */
export function logEntries(lines: LogLine[]): LogEntry[] {
  const sessions: LogSession[] = [];
  const open = new Map<string, LogSession>();
  const entries: LogEntry[] = [];
  const alone = (line: LogLine): LogEntry => ({ kind: "line", place: line.place, at: line.at, line });
  for (const line of lines) {
    const { who, text, place, at } = line;
    const task = line.task ?? undefined;
    const key = `${task ?? ""} ${who}`;
    if (who && (BEGINS.has(text) || (!open.has(key) && (line.step || ENDS.test(text))))) {
      const begun: LogSession = { kind: "session", place, at, who, task, lines: [] };
      sessions.push(begun);
      open.set(key, begun);
    }
    const session = who ? open.get(key) : undefined;
    if (!session) {
      entries.push(alone(line));
      continue;
    }
    session.lines.push(line);
    if (line.bad) session.bad = line;
    if (!line.step && ENDS.test(text)) {
      session.end = line;
      open.delete(key);
    }
  }
  for (const session of sessions) {
    if (session.end || session.lines.some((l) => l.step)) entries.push(session);
    else entries.push(...session.lines.map(alone));
  }
  return entries.sort((a, b) => b.place - a.place);
}

/** {place of a line: key} of the sessions, the first and the last line of each. A session keeps its key while lines come
 * before and after those that are read, or leave the page: what is open stays open. */
export function sessionKeys(entries: LogEntry[], before: Map<number, number>): Map<number, number> {
  const keys = new Map<number, number>();
  for (const entry of entries) {
    if (entry.kind !== "session") continue;
    const known = entry.lines.find((l) => before.has(l.place));
    const key = (known && before.get(known.place)) ?? entry.place;
    keys.set(entry.place, key).set(entry.lines.at(-1)?.place ?? entry.place, key);
  }
  const same = keys.size === before.size && [...keys].every(([place, key]) => before.get(place) === key);
  return same ? before : keys;
}
