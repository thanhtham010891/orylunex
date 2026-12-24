import { describe, expect, it } from "vitest";
import { tagsProblem } from "./bulkTags";

describe("tagsProblem", () => {
  it("follows the API's rules for the tags of several tasks", () => {
    expect(tagsProblem(["bug"], ["ui"])).toBe("");
    expect(tagsProblem(["12"], [])).toBe('A tag has no spaces or "#", and is not only digits.');
    // A tag to remove may be digits only: one may have been stored before that was refused.
    expect(tagsProblem([], ["12"])).toBe("");
    const eleven = Array.from({ length: 11 }, (_, i) => `t${i}`);
    expect(tagsProblem([], eleven)).toBe("At most 10 tags to add and 10 to remove.");
    expect(tagsProblem(eleven.slice(1), eleven.slice(1))).toBe("t1 cannot be both added and removed.");
    expect(tagsProblem(["x".repeat(31)], [])).toBe(`A tag has at most 30 characters: ${"x".repeat(31)} has 31.`);
  });
});
