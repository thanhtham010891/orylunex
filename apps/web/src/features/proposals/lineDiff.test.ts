import { describe, expect, it } from "vitest";
import { differBySpaces, lineDiff } from "./lineDiff";

const MARK = { removed: "-", added: "+", same: " ", skipped: "…" };
const told = (before: string, after: string) =>
  lineDiff(before, after)?.rows.map((r) => (r.kind === "skipped" ? `…${r.count}` : MARK[r.kind] + r.text));

describe("lineDiff", () => {
  it("shows the lines that change with one around them, and counts the others", () => {
    const before = ["# Notes", "", "One page", "No libraries", "Saved in the browser", "", "Tests: none"];
    const after = ["# Notes", "", "One page", "marked by CDN", "DOMPurify", "Saved in the browser", "", "Tests: none"];
    expect(told(before.join("\n"), after.join("\n"))).toEqual([
      "…2",
      " One page",
      "-No libraries",
      "+marked by CDN",
      "+DOMPurify",
      " Saved in the browser",
      "…2",
    ]);
  });

  it("tells two changes apart, at the ends too", () => {
    expect(told("a\nb\nc\nd\ne", "b\nc\nd\ne\nf")).toEqual(["-a", " b", "…2", " e", "+f"]);
  });

  it("says nothing when no line stays, none changes, or only blank ones stay", () => {
    expect(lineDiff("A list", "A list with colours")).toBeNull();
    expect(lineDiff("", "New")).toBeNull();
    expect(lineDiff("a\r\nb", "a\nb")).toBeNull();
    expect(lineDiff("a\n\nb", "c\n\nd")).toBeNull();
  });

  it("knows the lines that differ by their white space only", () => {
    const found = lineDiff("Top\nfoo bar\nold", "Top\nfoo\u00A0bar\nnew");
    expect([...differBySpaces(found?.rows ?? [])]).toEqual(["foo bar", "foo\u00A0bar"]);
  });

  it("leaves out no change of a text too long to compare line by line, and says so", () => {
    const lines = (word: string) => Array.from({ length: 2500 }, (_, i) => `${word} ${i}`);
    const found = lineDiff(["Top", ...lines("old")].join("\n"), ["Top", ...lines("new")].join("\n"));
    expect(found?.replaced).toBe(true);
    const rows = found?.rows ?? [];
    const of = (kind: string) => rows.filter((r) => r.kind === kind).map((r) => r.text);
    expect(of("removed")).toEqual(lines("old"));
    expect(of("added")).toEqual(lines("new"));
  });
});
