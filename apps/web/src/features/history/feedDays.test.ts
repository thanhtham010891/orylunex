import { describe, expect, it } from "vitest";
import { dayHeading, feedDays } from "./feedDays";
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

const shape = (events: ActivityEvent[]) =>
  feedDays(events, "UTC").map((d) => [d.day, d.runs.map((r) => r.events.map((e) => [e.event.id, e.times]))]);

describe("feedDays", () => {
  it("groups by day in the zone given, then by task and actor in a row, and counts identical events in a row", () => {
    const other = { id: 8, title: "Test" };
    const events = [
      event(9, "2026-12-18T09:00:00Z"),
      event(8, "2026-12-18T08:00:00Z"),
      event(7, "2026-12-18T07:00:00Z", { changes: { description: { from: 5, to: 0 } } }),
      event(6, "2026-12-18T06:00:00Z", { type: "commented", changes: { body: "a" } }),
      event(5, "2026-12-18T05:00:00Z", { type: "commented", changes: { body: "a" } }),
      event(4, "2026-12-18T04:00:00Z", { task: other }),
      event(3, "2026-12-18T03:00:00Z", { actor: null, via: null }),
      event(2, "2026-12-17T23:00:00Z"),
      event(1, "2026-12-17T22:00:00Z"),
    ];
    expect(shape(events)).toEqual([
      [
        "2026-12-18",
        [
          // Two edits of the description read alike; removing it does not; each comment is on its own.
          [
            [9, 2],
            [7, 1],
          ],
          [[6, 1]],
          [[5, 1]],
          [[4, 1]],
          [[3, 1]],
        ],
      ],
      ["2026-12-17", [[[2, 2]]]],
    ]);
    expect(feedDays(events, "Asia/Ho_Chi_Minh").map((d) => d.day)).toEqual(["2026-12-18"]);
  });

  it("never counts as one the changes of different values", () => {
    const status = (id: number, to: string) =>
      event(id, "2026-12-18T09:00:00Z", { changes: { status: { from: "open", to } } } as Partial<ActivityEvent>);
    expect(shape([status(3, "done"), status(2, "done"), status(1, "in_progress")])).toEqual([
      [
        "2026-12-18",
        [
          [
            [3, 2],
            [1, 1],
          ],
        ],
      ],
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
