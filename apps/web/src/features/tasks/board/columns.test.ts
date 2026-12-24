import { describe, expect, it } from "vitest";
import { DEV_STATUSES } from "../../projects/testing";
import { makeTask } from "../testing";
import type { Place } from "../types";
import { columnQuery, columnsOf, inColumn, placeAt, refusal, withMove } from "./columns";

const info = (i: number) => {
  const s = DEV_STATUSES[i];
  if (!s) throw new Error(`no status ${i}`);
  return { id: s.id, name: s.name, color: s.color, category: s.category };
};

describe("columnsOf", () => {
  it("makes a column per category without project statuses", () => {
    expect(columnsOf(undefined).map((c) => c.key)).toEqual(["open", "in_progress", "pending", "done"]);
  });

  it("makes a column per project status, and marks the first of each category", () => {
    const columns = columnsOf(DEV_STATUSES);
    expect(columns.map((c) => c.label)).toEqual(["To do", "In progress", "Review", "On hold", "Done"]);
    expect(columns.map((c) => c.firstOfCategory)).toEqual([true, true, false, true, true]);
  });
});

describe("inColumn and refusal", () => {
  const [todo, progress, , , done] = columnsOf(DEV_STATUSES);
  if (!todo || !progress || !done) throw new Error("columns");

  it("put a task in the column of its project status", () => {
    const task = makeTask({ status: "open", status_info: info(0) });
    expect(inColumn(task, todo)).toBe(true);
    expect(inColumn(task, progress)).toBe(false);
    expect(refusal(task, progress)).toBeNull();
  });

  it("refuse a status the task's type never has", () => {
    const milestone = makeTask({ type: "milestone", status: "open", status_info: info(0) });
    expect(refusal(milestone, progress)).toBe("A milestone is never in progress");
  });

  it("refuse Done to a task with open blockers", () => {
    const blocked = makeTask({ status: "open", status_info: info(0), blocked_by: { total: 1, open: 1 } });
    expect(refusal(blocked, done)).toMatch(/Blocked/);
    expect(refusal({ ...blocked, blocked_by: { total: 1, open: 0 } }, done)).toBeNull();
  });
});

describe("columnQuery", () => {
  it("keeps the filter, and shows the most recently done first", () => {
    const filter = { q: "report", sort: "due", order: "asc" } as const;
    const [open, , , done] = columnsOf(undefined).map((c) => columnQuery(filter, c));
    expect(open).toEqual({ ...filter, status: "open" });
    expect(done).toEqual({ q: "report", sort: "completed_at", order: "desc", status: "done" });
    const [todo] = columnsOf(DEV_STATUSES).map((c) => columnQuery(filter, c));
    expect(todo).toEqual({ ...filter, status_id: info(0).id });
  });
});

describe("withMove", () => {
  const [open, progress, pending] = columnsOf(undefined);
  if (!open || !progress || !pending) throw new Error("columns");
  const task = makeTask({ id: 1 });
  const other = makeTask({ id: 2 });
  const move = { task, to: progress.key };
  const ids = (shown: ReturnType<typeof withMove>) => [shown.cards.map((t) => t.id), shown.count];

  it("shows the card in its new column at once, and counts it there", () => {
    expect(ids(withMove(open, [task, other], 60, move))).toEqual([[2], 59]);
    expect(ids(withMove(progress, [], 0, move))).toEqual([[1], 1]);
    expect(withMove(progress, [], 0, move).cards[0]?.status).toBe("in_progress");
    expect(ids(withMove(pending, [], 4, move))).toEqual([[], 4]);
  });

  it("shows the card at its place in the manual order, in its own column too", () => {
    const [a, b, c] = [5, 6, 7].map((id) => makeTask({ id }));
    if (!a || !b || !c) throw new Error("tasks");
    const at = (place: Place, task = c) =>
      withMove(open, [a, b, c], 3, { task, to: open.key, place }).cards.map((t) => t.id);
    expect(at({ before: 5 })).toEqual([7, 5, 6]);
    expect(at({ after: 5 })).toEqual([5, 7, 6]);
    expect(at({ after: 7 }, a)).toEqual([6, 7, 5]);
    expect(at({ before: 99 })).toEqual([7, 5, 6]); // its neighbor has gone meanwhile
  });

  it("does not count it twice once the new tasks have arrived", () => {
    expect(ids(withMove(open, [other], 59, move))).toEqual([[2], 59]);
    expect(ids(withMove(progress, [task], 1, move))).toEqual([[1], 1]);
  });
});

describe("placeAt", () => {
  const [a, b, moved] = [makeTask({ id: 5 }), makeTask({ id: 6 }), makeTask({ id: 9 })];

  it("names the card below the gap, or the last card", () => {
    expect(placeAt([a, b], 0, moved)).toEqual({ before: 5 });
    expect(placeAt([a, b], 1, moved)).toEqual({ before: 6 });
    expect(placeAt([a, b], 2, moved)).toEqual({ after: 6 });
  });

  it("is null on both sides of the card itself, and in an empty column", () => {
    expect(placeAt([a, b], 0, a)).toBeNull();
    expect(placeAt([a, b], 1, a)).toBeNull();
    expect(placeAt([a, b], 2, a)).toEqual({ after: 6 });
    expect(placeAt([], 0, moved)).toBeNull();
  });
});
