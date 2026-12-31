import { describe, expect, it } from "vitest";
import { conflictRows } from "./conflictRows";
import { lineNow } from "./lineNow";

describe("a line of a text that was edited since", () => {
  it.each([
    ["nothing changed", "a\nb\nc", 2, 2],
    ["edited below it", "a\nb\nX", 2, 2],
    ["two lines more above it", "x\ny\na\nb\nc", 2, 4],
    ["one line less above it", "b\nc", 2, 1],
    ["edited above and below it", "x\nX\nb\nX", 2, 3],
    ["edited itself", "a\nB\nc", 2, null],
    ["gone", "a\nc", 2, null],
    ["there twice, edited around", "X\nb\nb\nX", 2, null],
    ["only its line ends changed", "a\r\nb\r\nc", 2, 2],
  ])("%s", (_, now, line, found) => {
    expect(lineNow("a\nb\nc", now, line)).toBe(found);
  });
});

describe("what two admins would lose", () => {
  it("is named when only empty lines differ", () => {
    expect(conflictRows("a\n\n\nb", "a\nb")).toEqual([
      { field: "Only empty lines differ", mine: "4 lines", theirs: "2 lines" },
    ]);
  });
});
