import { describe, expect, it } from "vitest";
import { scheduleConflictRows, scheduleInput, scheduleValues, validateSchedule } from "./scheduleFormValues";
import { makeSchedule } from "./testing";

const values = (patch: Partial<ReturnType<typeof scheduleValues>> = {}) => ({
  ...scheduleValues(makeSchedule()),
  ...patch,
});

describe("schedule form values", () => {
  it("read a saved schedule and send it back unchanged", () => {
    const schedule = makeSchedule({ tags: ["a"], project_id: 2 });
    expect(scheduleInput(scheduleValues(schedule))).toEqual({
      title: schedule.title,
      description: "",
      priority: "medium",
      tags: ["a"],
      project_id: 2,
      rule: schedule.rule,
    });
  });

  it("take the preset project of a new schedule", () => {
    expect(scheduleValues(null, 5).projectId).toBe("5");
  });
});

describe("validateSchedule", () => {
  it("accepts a complete schedule", () => {
    expect(validateSchedule(values())).toEqual({});
  });

  it("refuses a tag longer than the server takes", () => {
    expect(validateSchedule(values({ tagsText: "a".repeat(30) }))).toEqual({});
    expect(validateSchedule(values({ tagsText: "a".repeat(31) })).tags).toBe("A tag has at most 30 characters.");
  });

  it("says how much to remove from a description over the limit", () => {
    expect(validateSchedule(values({ description: "x".repeat(50_001) })).description).toBe(
      "At most 50,000 characters: remove 1.",
    );
  });

  it("needs a title, valid tags and a complete rule", () => {
    expect(validateSchedule(values({ title: " " }))).toEqual({ title: "Title is required." });
    expect(validateSchedule(values({ tagsText: "#a" })).tags).toBeDefined();
    expect(validateSchedule(values({ rule: { ...makeSchedule().rule, starts_on: "" } })).rule).toBe(
      "Choose the date of the first run.",
    );
  });

  it("lists only the fields that differ in a conflict", () => {
    const rows = scheduleConflictRows(values({ title: "Mine" }), makeSchedule({ title: "Theirs" }));
    expect(rows).toEqual([{ field: "Title", mine: "Mine", theirs: "Theirs" }]);
  });
});
