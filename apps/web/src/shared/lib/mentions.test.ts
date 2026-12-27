import { describe, expect, it } from "vitest";
import { AGENT_MENTION, MAX_NAMED, MENTION, mentionAt, mentionedIds, taskNumber } from "./mentions";

const ids = (text: string) => [...text.matchAll(MENTION)].map((m) => Number(m[1]));

describe("mentions", () => {
  it("finds #12 as a word of its own, as the server does", () => {
    expect(ids("See #12 and #3, then (#4). #5!")).toEqual([12, 3, 4, 5]);
    expect(ids("page#12 /#13 &#14; ##15 @#16 #0 #017 #12abc é#18")).toEqual([]);
  });

  it("finds @7 as a word of its own, as the server does", () => {
    const agents = (text: string) => [...text.matchAll(AGENT_MENTION)].map((m) => Number(m[1]));
    expect(agents("@7 hi, (@8), @9! cc @10.")).toEqual([7, 8, 9, 10]);
    expect(agents("me@7 v1.@7 /@7 -@7 @@7 #12@7 @7-b @7x @1234567890 @٣ @07 @0")).toEqual([]);
  });

  it("knows the mention typed before the caret", () => {
    expect(mentionAt("See #chec", 9)).toEqual({ mark: "#", query: "chec", start: 4 });
    expect(mentionAt("#", 1)).toEqual({ mark: "#", query: "", start: 0 });
    expect(mentionAt("See #check it", 13)).toBeNull();
    expect(mentionAt("page#12", 7)).toBeNull();
    expect(mentionAt("Hi @sample.pm-2", 15)).toEqual({ mark: "@", query: "sample.pm-2", start: 3 });
    expect(mentionAt("@", 1)).toEqual({ mark: "@", query: "", start: 0 });
    expect(mentionAt("me@site", 7)).toBeNull();
  });

  it("reads a search of only #12 as a task's number", () => {
    expect(taskNumber(" #12 ")).toBe(12);
    expect(taskNumber("#12 bug")).toBeNull();
    expect(taskNumber("#bug")).toBeNull();
  });

  it("reads the tasks texts name, each once, in order, keeping the first texts' when there are too many", () => {
    expect(mentionedIds(["#9 and #3", "#3 again, #7"])).toEqual([3, 7, 9]);
    // Lists show the newest first: the tasks they name stay chips, not the lowest numbers.
    const newest = Array.from({ length: MAX_NAMED }, (_, i) => `#${1000 + i}`).join(" ");
    const ids = mentionedIds([newest, "#1 #2"]);
    expect(ids).toHaveLength(MAX_NAMED);
    expect(ids).not.toContain(1);
  });
});
