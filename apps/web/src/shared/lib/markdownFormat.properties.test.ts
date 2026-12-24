import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import { applyEdit, formatText, type Format } from "./markdownFormat";

// Text made mostly of what the formats read: marks, list markers, new lines.
const text = fc.string({ unit: fc.constantFrom("a", "b", " ", "*", "_", "`", "-", "[", "]", "x", "1", ".", "\n") });
const selected = text.chain((t) =>
  fc
    .tuple(fc.nat({ max: t.length }), fc.nat({ max: t.length }))
    .map(([a, b]) => ({ text: t, start: Math.min(a, b), end: Math.max(a, b) })),
);
const formats = fc.constantFrom<Format>("bold", "italic", "code", "link", "bullets", "numbers", "tasks");

describe("formatText on generated text", () => {
  it("changes a part of the text and selects inside the new text", async () => {
    await fc.assert(
      fc.property(selected, formats, ({ text, start, end }, format) => {
        const edit = formatText(text, start, end, format);
        const after = applyEdit(text, edit);
        expect(0 <= edit.from && edit.from <= edit.to && edit.to <= text.length).toBe(true);
        expect(0 <= edit.select[0] && edit.select[0] <= edit.select[1] && edit.select[1] <= after.length).toBe(true);
        expect(edit.from).toBeLessThanOrEqual(start);
      }),
    );
  });

  it("puts marks around a selection and takes them off again", async () => {
    const words = selected.filter(({ text, start, end }) => end > start && !text.slice(start, end).includes("\n"));
    await fc.assert(
      fc.property(words, fc.constantFrom<Format>("bold", "italic", "code"), ({ text, start, end }, format) => {
        const once = formatText(text, start, end, format);
        const marked = applyEdit(text, once);
        const twice = formatText(marked, once.select[0], once.select[1], format);
        expect(applyEdit(marked, twice)).toBe(text);
        expect(twice.select).toEqual([start, end]);
      }),
    );
  });

  it("makes whole lines a list, leaves the other lines, and makes them plain again", async () => {
    const plain = selected.filter(({ text }) => text.split("\n").every((line) => !/^(- |\d+\. )/.test(line)));
    await fc.assert(
      fc.property(plain, fc.constantFrom<Format>("bullets", "numbers", "tasks"), ({ text, start, end }, format) => {
        const once = formatText(text, start, end, format);
        expect(once.from === 0 || text[once.from - 1] === "\n").toBe(true);
        expect(once.to === text.length || text[once.to] === "\n").toBe(true);
        // A selection that ends at the start of a line does not touch that line.
        if (end > start && text[end - 1] === "\n") expect(once.to).toBeLessThan(end);
        const listed = applyEdit(text, once);
        const twice = formatText(listed, once.select[0], once.select[1], format);
        expect(applyEdit(listed, twice)).toBe(text);
      }),
    );
  });
});
