import { describe, expect, it } from "vitest";
import type { Actor } from "../types";
import { parseNewTask, suggestionsForNew } from "./words";

const ACTORS: Actor[] = [
  { id: 1, name: "alice", kind: "human", disabled: false },
  { id: 2, name: "bob", kind: "human", disabled: true },
  { id: 4, name: "Dev-Bot", kind: "agent" },
];
const parse = (text: string) => parseNewTask(text, ACTORS, 1);
const plain = { tags: [], priority: "medium", assignee_id: null };

describe("parseNewTask", () => {
  it("takes the tags, the priority and the assignee out of the title", () => {
    expect(parse("  Fix #Bug the !HIGH login @dev-bot #web #bug ")).toEqual({
      title: "Fix the login",
      tags: ["bug", "web"],
      priority: "high",
      assignee_id: 4,
    });
    expect(parse("Call the bank @Me")).toEqual({ ...plain, title: "Call the bank", assignee_id: 1 });
  });

  it.each(["See #12", "Ask @carol", "Ask @bob", "Do it !urgent", "Plan is:milestone is:overdue", "Mail me@alice"])(
    "keeps what sets nothing in the title: %s",
    (text) => {
      expect(parse(text)).toEqual({ ...plain, title: text });
    },
  );

  it("keeps a second priority, a second name and an 11th tag in the title", () => {
    expect(parse("Go !low !high @alice @dev-bot")).toEqual({
      ...plain,
      title: "Go !high @dev-bot",
      priority: "low",
      assignee_id: 1,
    });
    const read = parse(Array.from({ length: 11 }, (_, i) => `#t${i}`).join(" "));
    expect([read.tags.length, read.title]).toEqual([10, "#t10"]);
  });

  it("knows no @me before the session is read", () => {
    expect(parseNewTask("Call @me", ACTORS, undefined).title).toBe("Call @me");
  });
});

describe("suggestionsForNew", () => {
  it("offers tags, priorities and people, not what only a search asks for", () => {
    const values = (token: string) =>
      suggestionsForNew(token, [{ name: "bug", tasks: 2 }], [], ["alice"]).map((s) => s.value);
    expect(values("#b")).toEqual(["#bug"]);
    expect(values("!h")).toEqual(["!high"]);
    expect(values("@")).toEqual(["@me", "@alice"]);
    expect(values("is:")).toEqual([]);
  });
});
