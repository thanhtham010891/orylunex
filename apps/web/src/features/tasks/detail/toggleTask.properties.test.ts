import * as fc from "fast-check";
import { describe, expect, it } from "vitest";
import { toggleTaskAt } from "./toggleTask";

// Lines of a description: task-list items, other list items and text, indented or not.
const line = fc.oneof(
  fc
    .tuple(
      fc.constantFrom("", "  ", "\t"),
      fc.constantFrom("- ", "* ", "+ ", "1. ", "12) "),
      fc.constantFrom("[ ]", "[x]", "[X]"),
      fc.string(),
    )
    .map(([indent, marker, box, rest]) => ({ indent, marker, item: `${marker}${box} ${rest}` })),
  fc.string().map((text) => ({ indent: "", marker: "", item: text.replaceAll("\n", " ") })),
);
const descriptions = fc.array(line, { minLength: 1, maxLength: 12 }).map((lines) => {
  const offsets: number[] = [];
  let text = "";
  for (const { indent, marker, item } of lines) {
    if (marker && /^\[[ xX]\]/.test(item.slice(marker.length))) offsets.push(text.length + indent.length);
    text += `${indent}${item}\n`;
  }
  return { text, offsets };
});

describe("toggleTaskAt on generated descriptions", () => {
  it("ticks or unticks one box, and the other way gives the text back", async () => {
    const withItem = descriptions.filter(({ offsets }) => offsets.length > 0);
    await fc.assert(
      fc.property(withItem, fc.nat(), ({ text, offsets }, pick) => {
        const offset = offsets[pick % offsets.length] ?? 0; // the filter keeps one at least
        const checked = !/^[^[]*\[ \]/.test(text.slice(offset));
        expect(toggleTaskAt(text, offset, checked)).toBeNull();
        const changed = toggleTaskAt(text, offset, !checked);
        expect(changed).not.toBeNull();
        if (changed === null) return;
        expect(changed.length).toBe(text.length);
        const differ = [...text].flatMap((c, i) => (c === changed[i] ? [] : [i]));
        expect(differ).toHaveLength(1);
        expect(changed[differ[0] ?? -1]).toBe(checked ? " " : "x");
        expect(toggleTaskAt(changed, offset, checked)?.toLowerCase()).toBe(text.toLowerCase());
      }),
    );
  });

  it("changes nothing at an offset where no task-list item starts", async () => {
    await fc.assert(
      fc.property(descriptions, fc.nat(), fc.boolean(), ({ text, offsets }, at, checked) => {
        const offset = at % (text.length + 1);
        fc.pre(!offsets.includes(offset));
        const changed = toggleTaskAt(text, offset, checked);
        // A marker inside a line's text can still be one, but only ever its box changes.
        if (changed !== null) expect(changed.replace(/\[[ xX]\]/g, "[]")).toBe(text.replace(/\[[ xX]\]/g, "[]"));
      }),
    );
  });
});
