import { describe, expect, it } from "vitest";
import { makeTask } from "../testing";
import { taskInput, taskValues, validate } from "./taskFormValues";

const values = (patch: Partial<ReturnType<typeof taskValues>> = {}) => ({
  ...taskValues(null, "normal"),
  title: "A",
  ...patch,
});

describe("task form values", () => {
  it("reads a saved task and sends it back unchanged", () => {
    const task = makeTask({ title: "T", tags: ["a", "b"], due: "2027-01-05", due_time: "09:00", project_id: 4 });
    expect(taskInput(taskValues(task, "normal"), false)).toEqual({
      title: "T",
      description: "",
      priority: "medium",
      due: "2027-01-05",
      tags: ["a", "b"],
      project_id: 4,
      start_date: null,
      start_time: null,
      due_time: "09:00",
    });
  });

  it("sends the type only when creating, and drops a time without its date", () => {
    const input = taskInput(values({ startTime: "10:00", dueTime: "11:00" }), true);
    expect(input).toMatchObject({ type: "normal", start_time: null, due_time: null });
  });

  it("gives a milestone no start", () => {
    const input = taskInput(values({ type: "milestone", start: "2027-01-01", due: "2027-01-02" }), true);
    expect(input).toMatchObject({ start_date: null, start_time: null, due: "2027-01-02" });
  });

  it("takes the preset project of a new task", () => {
    expect(taskValues(null, "normal", 9).projectId).toBe("9");
  });
});

describe("validate", () => {
  it("accepts a complete task", () => {
    expect(validate(values())).toEqual({});
  });

  it("needs a title, and a date for a milestone", () => {
    expect(validate(values({ title: "  " }))).toEqual({ title: "Title is required." });
    expect(validate(values({ type: "milestone" }))).toEqual({ due: "A milestone needs a date." });
  });

  it("keeps the start before the due date and time", () => {
    expect(validate(values({ start: "2027-01-03", due: "2027-01-02" })).start).toBeDefined();
    const sameDay = { start: "2027-01-02", due: "2027-01-02" };
    expect(validate(values({ ...sameDay, startTime: "10:00", dueTime: "09:00" })).due).toBeDefined();
    expect(validate(values({ ...sameDay, startTime: "09:00", dueTime: "10:00" }))).toEqual({});
  });

  it("says how much to remove from a description over the limit", () => {
    expect(validate(values({ description: "x".repeat(50_000) }))).toEqual({});
    expect(validate(values({ description: "x".repeat(50_003) })).description).toBe(
      "At most 50,000 characters: remove 3.",
    );
  });

  it("checks the tags", () => {
    expect(validate(values({ tagsText: "a b" })).tags).toBe("Tags cannot contain spaces or '#', nor be only digits.");
    expect(validate(values({ tagsText: "12" })).tags).toBe("Tags cannot contain spaces or '#', nor be only digits.");
    expect(validate(values({ tagsText: "x".repeat(31) })).tags).toBe("Tags can be at most 30 characters.");
    expect(validate(values({ tagsText: Array.from({ length: 11 }, (_, i) => `t${i}`).join(",") })).tags).toBe(
      "At most 10 tags.",
    );
  });
});
