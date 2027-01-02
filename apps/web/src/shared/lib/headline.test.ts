import { describe, expect, it } from "vitest";
import { headline } from "./headline";

describe("headline", () => {
  it.each([
    ["Which source?\n\nPick one.", "Which source?", "Pick one."],
    ["## M2 is **done**\nIt runs `npm test`.", "M2 is done", "It runs `npm test`."],
    ["Which source?\nPick one.", "Which source?", "Pick one."],
    ["Blue or green?", "Blue or green?", ""],
  ])("takes the first line of %j", (text, title, rest) => {
    expect(headline(text)).toEqual({ title, rest });
  });

  it.each([
    "One sentence that\ngoes on.",
    "- a list\n- of two",
    "See [this](https://example.org)\n\nMore",
    "Is #12 done?",
    "x".repeat(111),
    "<b>Hi</b>",
    "",
  ])("leaves %j whole", (text) => {
    expect(headline(text)).toBeNull();
  });

  it("leaves the spaces that begin what is left, as they mean something in markdown", () => {
    expect(headline("Title\n\n  - a\n  - b\n")?.rest).toBe("  - a\n  - b");
  });
});
