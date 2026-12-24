import { describe, expect, it } from "vitest";
import { AGENT_MENTION, MENTION } from "./mentions";
import { fileIdOf, fileLink } from "./fileLinks";

describe("fileLinks", () => {
  it("reads the number of a file's address, and of nothing else", () => {
    expect(fileIdOf("attachment:12")).toBe(12);
    for (const url of ["attachment:0", "attachment:1/2", "attachment:", "https://x.org/attachment:1", undefined])
      expect(fileIdOf(url)).toBeNull();
  });

  it("names a file, an image as a picture, with what markdown would read escaped", () => {
    expect(fileLink({ id: 3, name: "plan-dry_run.md", image: false })).toBe("[plan-dry_run.md](attachment:3)");
    expect(fileLink({ id: 4, name: "a [b]*_.png", image: true })).toBe("![a \\[b\\]\\*\\_.png](attachment:4)");
    // The number of a task or an agent in a name is no mention of it.
    const text = fileLink({ id: 5, name: "Fix #12 @7.md", image: false });
    expect(text).toBe("[Fix &#35;12 &#64;7.md](attachment:5)");
    expect([...text.matchAll(MENTION), ...text.matchAll(AGENT_MENTION)]).toEqual([]);
  });
});
