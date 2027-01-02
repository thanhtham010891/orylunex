import { describe, expect, it } from "vitest";
import { dayHeading, feedDays, timeOf } from "./feedDays";
import type { ActivityEvent } from "./types";

const dev = { id: 2, name: "dev-bot", kind: "agent" as const };

function event(id: number, at: string, fields: Partial<ActivityEvent> = {}): ActivityEvent {
  return {
    id,
    task_id: 7,
    type: "updated",
    changes: { description: { from: 10, to: 10 + id } },
    created_at: at,
    via: "assistant",
    actor: dev,
    task: { id: 7, title: "Build" },
    ...fields,
  } as ActivityEvent;
}

/** Of each day, its tasks, each with what shows at once and what is folded: the events, and how often each came. */
const shape = (events: ActivityEvent[]) =>
  feedDays(events, "UTC").map(({ day, groups }) => [
    day,
    ...groups.map(({ task, shown, rest }) => [
      task.id,
      ...[shown, rest].map((of) => of.map(({ event, times }) => `${event.id}x${times}`).join(" ")),
    ]),
  ]);

describe("feedDays", () => {
  it("groups by day in the zone given, then by task, and counts identical events in a row", () => {
    const events = [
      event(9, "2026-12-18T09:00:00Z"),
      event(8, "2026-12-18T08:00:00Z"),
      event(7, "2026-12-18T07:00:00Z", { changes: { description: { from: 5, to: 0 } } }),
      event(4, "2026-12-18T04:00:00Z", { task: { id: 8, title: "Test" } }),
      event(3, "2026-12-18T03:00:00Z", { actor: null, via: null }),
      event(2, "2026-12-17T23:00:00Z"),
      event(1, "2026-12-17T22:00:00Z"),
    ];
    // Two edits of the description read alike; removing it does not, nor does the edit of somebody else.
    expect(shape(events)).toEqual([
      ["2026-12-18", [7, "9x2 7x1 3x1", ""], [8, "4x1", ""]],
      ["2026-12-17", [7, "2x2", ""]],
    ]);
    expect(feedDays(events, "Asia/Ho_Chi_Minh").map((d) => d.day)).toEqual(["2026-12-18"]);
  });

  it("folds the older ones of many, and the notes agents wrote for themselves", () => {
    const said = (id: number, body = "a", note = false) =>
      event(id, "2026-12-18T09:00:00Z", { type: "commented", changes: note ? { body, note } : { body } });
    const folded = (...events: ActivityEvent[]) => shape(events)[0]?.slice(1);
    expect(folded(said(5), said(4), said(3), said(2), said(1))).toEqual([[7, "5x1 4x1 3x1", "2x1 1x1"]]);
    expect(folded(said(4), said(3), said(2), said(1))).toEqual([[7, "4x1 3x1 2x1 1x1", ""]]);
    expect(folded(said(3, "b", true), said(2), said(1, "c", true))).toEqual([[7, "2x1", "3x1 1x1"]]);
  });

  it("puts the tasks of a day in the order of the times that are shown", () => {
    const at = (id: number, hour: string, task: number, note = false) =>
      event(id, `2026-12-18T${hour}:00:00Z`, {
        type: "commented",
        changes: note ? { body: "a", note } : { body: "a" },
        task: { id: task, title: "T" },
      });
    const [day] = feedDays([at(3, "12", 7, true), at(2, "11", 8), at(1, "09", 7)], "UTC");
    expect(day?.groups.map((g) => [g.task.id, timeOf(g).slice(11, 13)])).toEqual([
      [8, "11"],
      [7, "09"],
    ]);
  });

  it("never counts as one the changes of different values", () => {
    const status = (id: number, to: string) =>
      event(id, "2026-12-18T09:00:00Z", { changes: { status: { from: "open", to } } } as Partial<ActivityEvent>);
    expect(shape([status(3, "done"), status(2, "done"), status(1, "in_progress")])).toEqual([
      ["2026-12-18", [7, "3x2 1x1", ""]],
    ]);
  });
});

describe("dayHeading", () => {
  it("says Today and Yesterday, else the date, with its year when not this one", () => {
    expect(dayHeading("2026-12-18", "2026-12-18")).toBe("Today");
    expect(dayHeading("2026-12-17", "2026-12-18")).toBe("Yesterday");
    expect(dayHeading("2026-12-14", "2026-12-18")).toMatch(/Dec/);
    expect(dayHeading("2026-12-14", "2026-12-18")).not.toMatch(/2026/);
    expect(dayHeading("2025-12-31", "2026-01-01")).toBe("Yesterday");
    expect(dayHeading("2025-12-14", "2026-01-01")).toMatch(/2025/);
  });
});
