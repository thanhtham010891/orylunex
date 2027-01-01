import { isNote, isSaid, type TaskEvent } from "./types";

/** One entry of a task's history: what somebody said, a change, or the notes in a row of one agent for itself. */
export interface Entry {
  kind: "said" | "change" | "notes";
  events: [TaskEvent, ...TaskEvent[]];
}

export function entriesOf(events: TaskEvent[]): Entry[] {
  const entries: Entry[] = [];
  for (const event of events) {
    const last = entries.at(-1);
    if (isNote(event) && last?.kind === "notes" && last.events[0].actor?.id === event.actor?.id)
      last.events.push(event);
    else entries.push({ kind: isNote(event) ? "notes" : isSaid(event) ? "said" : "change", events: [event] });
  }
  return entries;
}
