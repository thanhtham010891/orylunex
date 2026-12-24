import { describe, expect, it } from "vitest";
import { csvRows, indentJson, startOf } from "./fileText";

describe("startOf", () => {
  it("cuts a long text at the end of a line, and never inside a character", () => {
    expect(startOf("short", 10)).toBe("short");
    expect(startOf("one\ntwo\nthree", 9)).toBe("one\ntwo");
    expect(startOf("ab😀", 3)).toBe("ab");
    // A line that ends near the start would leave almost nothing.
    expect(startOf("[\n" + "x".repeat(20), 10)).toBe("[\nxxxxxxxx");
  });
});

describe("indentJson", () => {
  it("puts each value on its line and changes nothing else", () => {
    const text = '{"a":[1, 12345678901234567890],"a":"x, {y}: \\"z\\"","e":[ ],"o":{}}';
    expect(indentJson(text)).toBe(
      '{\n  "a": [\n    1,\n    12345678901234567890\n  ],\n  "a": "x, {y}: \\"z\\"",\n  "e": [],\n  "o": {}\n}',
    );
  });

  it("takes a text cut anywhere, a long string, and deep nesting", () => {
    expect(indentJson('{"a": "cut he')).toBe('{\n  "a": "cut he');
    const long = `"${"x".repeat(200_000)}"`;
    expect(indentJson(long)).toBe(long);
    expect(indentJson("[".repeat(50_000)).length).toBeLessThan(5_000_000);
  });
});

describe("csvRows", () => {
  it("reads quoted values, with separators, line breaks and quotes in them", () => {
    expect(csvRows('a,b\r\n"x, y","say ""hi""\nthere"\r\n\r\n1,\n')).toEqual([
      ["a", "b"],
      ["x, y", 'say "hi"\nthere'],
      ["1", ""],
    ]);
  });

  it("finds the separator, and stops at the most rows", () => {
    expect(csvRows("a;b\n1,5;2")).toEqual([
      ["a", "b"],
      ["1,5", "2"],
    ]);
    expect(csvRows('"Name, first, last";Age\nx;1')).toEqual([
      ["Name, first, last", "Age"],
      ["x", "1"],
    ]);
    expect(csvRows("\na;b;c\n1;2;3")[0]).toEqual(["a", "b", "c"]);
    expect(csvRows("a\n1\n2\n3", 2)).toEqual([["a"], ["1"]]);
  });
});
