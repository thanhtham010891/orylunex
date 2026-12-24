import { describe, expect, it } from "vitest";
import { applyEdit, formatText, type Format } from "./markdownFormat";

/** `text` with its selection written as « and »; the result is written the same way. */
function format(marked: string, kind: Format): string {
  const start = marked.indexOf("«");
  const end = marked.indexOf("»") - 1;
  const text = marked.replace("«", "").replace("»", "");
  const edit = formatText(text, start, end, kind);
  const after = applyEdit(text, edit);
  const [a, b] = edit.select;
  return `${after.slice(0, a)}«${after.slice(a, b)}»${after.slice(b)}`;
}

describe("formatText", () => {
  it("wraps the selection in marks, and takes them off again", () => {
    expect(format("a «word» b", "bold")).toBe("a **«word»** b");
    expect(format("a **«word»** b", "bold")).toBe("a «word» b");
    expect(format("a «word» b", "italic")).toBe("a _«word»_ b");
    expect(format("a «word» b", "code")).toBe("a `«word»` b");
  });

  it("without a selection, writes a placeholder to type over", () => {
    expect(format("a «» b", "bold")).toBe("a **«bold text»** b");
    expect(format("«»", "italic")).toBe("_«italic text»_");
  });

  it("makes code over several lines a block", () => {
    expect(format("x «one\ntwo»", "code")).toBe("x \n```\n«one\ntwo»\n```\n");
    expect(format("«one\ntwo\n»", "code")).toBe("```\n«one\ntwo»\n```\n");
  });

  it("links the selection, with the address selected", () => {
    expect(format("see «docs» now", "link")).toBe("see [docs](«https://») now");
    expect(format("«»", "link")).toBe("[«link text»](https://)");
  });

  it("makes the lines touched a list, numbered in order", () => {
    expect(format("intro\no«ne\ntw»o\nend", "bullets")).toBe("intro\n«- one\n- two»\nend");
    expect(format("«one\ntwo»", "numbers")).toBe("«1. one\n2. two»");
    expect(format("«one»", "tasks")).toBe("«- [ ] one»");
  });

  it("makes the first line a list when the text starts with an empty line", () => {
    expect(format("«»\nnext", "bullets")).toBe("- «»\nnext");
    expect(format("«»\n", "tasks")).toBe("- [ ] «»\n");
  });

  it("takes a list off when every line is one, and changes another list to this one", () => {
    expect(format("«- one\n- two»", "bullets")).toBe("«one\ntwo»");
    expect(format("«- [x] done\n- [ ] todo»", "tasks")).toBe("«done\ntodo»");
    expect(format("«- one\n2. two»", "numbers")).toBe("«1. one\n2. two»");
    // A task line is not a bullet: bullets turn it into one.
    expect(format("«- [ ] one»", "bullets")).toBe("«- one»");
  });

  it("keeps a box typed at the start of a line as text in a bullet, and gives it back", () => {
    expect(format("«[x] one\n[ ] two»", "bullets")).toBe("«- \\[x] one\n- \\[ ] two»");
    expect(format("«- \\[x] one\n- \\[ ] two»", "bullets")).toBe("«[x] one\n[ ] two»");
    expect(format("«- \\[x] one»", "numbers")).toBe("«1. [x] one»");
  });

  it("on an empty line, puts the caret after the marker", () => {
    expect(format("one\n«»", "tasks")).toBe("one\n- [ ] «»");
  });

  it("leaves out a line the selection only reaches the start of", () => {
    expect(format("«one\n»two", "bullets")).toBe("«- one»\ntwo");
  });
});
