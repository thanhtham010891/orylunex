import { describe, expect, it } from "vitest";
import { parseSearch, tokenAt, writeSearch } from "./searchQuery";
import { suggestionsFor } from "./words";

describe("parseSearch", () => {
  it("reads tags, a priority, types and overdue, and searches the rest as text", () => {
    expect(parseSearch("fix #Bug !HIGH is:milestone is:task login is:overdue #mobile")).toEqual({
      text: "fix login",
      tags: ["bug", "mobile"],
      priority: "high",
      types: ["milestone", "normal"],
      overdue: true,
      unknown: [],
    });
  });

  it("keeps what is not a filter as text, and names the filters it does not know", () => {
    expect(parseSearch("issue # 12 !urgent is:closed #a,b")).toEqual({
      text: "issue # 12 !urgent is:closed #a,b",
      tags: [],
      priority: undefined,
      types: [],
      overdue: false,
      unknown: ["!urgent", "is:closed"],
    });
  });

  it("keeps the first priority, each tag and type once, and at most 10 tags", () => {
    const many = Array.from({ length: 12 }, (_, i) => `#t${i}`).join(" ");
    expect(parseSearch(`!low !high #a #A is:run is:run ${many}`)).toMatchObject({
      priority: "low",
      types: ["schedule"],
      unknown: ["!high", "#t9", "#t10", "#t11"],
    });
    expect(parseSearch(many).tags).toHaveLength(10);
  });
});

describe("parseSearch of an assignee", () => {
  it("reads the first @name, and keeps the others and what cannot be a name as text", () => {
    expect(parseSearch("@dev-bot login @qa @1x @")).toMatchObject({
      assignee: "dev-bot",
      text: "login @qa @1x @",
      unknown: ["@qa"],
    });
    expect(parseSearch("@none").assignee).toBe("none");
    expect(parseSearch("@None").assignee).toBe("none");
    expect(writeSearch({ text: "x", tags: ["a"], types: [], overdue: false, assignee: "qa" })).toBe("#a @qa x");
  });

  it("offers the people and nobody after @, in any case", () => {
    expect(suggestionsFor("@D", [], [], ["dev-bot", "Me"]).map((s) => s.value)).toEqual(["@dev-bot"]);
    expect(suggestionsFor("@", [], [], ["alice"]).map((s) => s.value)).toEqual(["@me", "@alice", "@none"]);
    expect(suggestionsFor("@me", [], [], ["Me"])).toEqual([]);
  });
});

describe("writeSearch", () => {
  it("writes the filters back as the user would type them, the text last", () => {
    const filters = { text: "login", tags: ["bug"], priority: "high" as const, types: ["schedule"], overdue: true };
    expect(writeSearch(filters)).toBe("#bug !high is:run is:overdue login");
    expect(parseSearch(writeSearch(filters))).toMatchObject(filters);
    expect(writeSearch({ text: "", tags: [], types: [], overdue: false })).toBe("");
  });
});

describe("tokenAt", () => {
  it("is the word the caret ends, from its start", () => {
    expect(tokenAt("fix #bu", 7)).toEqual({ token: "#bu", start: 4 });
    expect(tokenAt("fix #bu login", 7)).toEqual({ token: "#bu", start: 4 });
    expect(tokenAt("fix ", 4)).toEqual({ token: "", start: 4 });
  });
});

describe("suggestionsFor", () => {
  const tags = [
    { name: "bug", tasks: 4 },
    { name: "build", tasks: 2 },
    { name: "home", tasks: 1 },
  ];

  it("offers the tags in use, the priorities and the types that start like the word", () => {
    expect(suggestionsFor("#bu", tags, []).map((s) => s.value)).toEqual(["#bug", "#build"]);
    expect(suggestionsFor("#", tags, ["home"]).map((s) => s.value)).toEqual(["#bug", "#build"]);
    expect(suggestionsFor("!h", tags, []).map((s) => s.value)).toEqual(["!high"]);
    expect(suggestionsFor("!", tags, []).map((s) => s.value)).toEqual(["!high", "!medium", "!low"]);
    expect(suggestionsFor("is:m", tags, []).map((s) => s.value)).toEqual(["is:milestone"]);
    expect(suggestionsFor("is:", tags, []).map((s) => s.value)).toEqual([
      "is:task",
      "is:run",
      "is:milestone",
      "is:overdue",
    ]);
  });

  it("offers nothing for plain words, or for a word already complete", () => {
    expect(suggestionsFor("bug", tags, [])).toEqual([]);
    expect(suggestionsFor("#bug", [{ name: "bug", tasks: 4 }], [])).toEqual([]);
    expect(suggestionsFor("!high", tags, [])).toEqual([]);
  });
});
