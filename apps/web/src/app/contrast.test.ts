import { readFileSync } from "node:fs";
import { describe, expect, it } from "vitest";

// WCAG AA: text is at least 4.5:1 on what it is drawn on. Reads the tokens of index.css, one block per theme.
type Rgb = [number, number, number];
const css = readFileSync("src/app/index.css", "utf8");

function tokens(selector: string): Record<string, string> {
  const block = css.slice(css.indexOf(`${selector} {`)).split("}")[0] ?? "";
  return Object.fromEntries([...block.matchAll(/--([\w-]+): ([^;]+);/g)].map((m) => [m[1] ?? "", m[2] ?? ""]));
}

/** "#rrggbb", or "rgb(r g b / a)" laid over `under`. */
function color(value: string, under: Rgb): Rgb {
  if (value.startsWith("#")) return [1, 3, 5].map((i) => parseInt(value.slice(i, i + 2), 16)) as Rgb;
  const [r = 0, g = 0, b = 0, a = 1] = (value.match(/[\d.]+/g) ?? []).map(Number);
  return [r, g, b].map((c, i) => c * a + (under[i] ?? 0) * (1 - a)) as Rgb;
}

function luminance(rgb: Rgb): number {
  const [r = 0, g = 0, b = 0] = rgb.map((c) => {
    const v = c / 255;
    return v <= 0.04045 ? v / 12.92 : ((v + 0.055) / 1.055) ** 2.4;
  });
  return 0.2126 * r + 0.7152 * g + 0.0722 * b;
}

const SURFACES = ["bg", "sidebar", "surface", "surface-2"];
const TONES = ["primary", "danger", "success", "warning", "info"];
/** [text, what it is drawn on] */
const PAIRS: [string, string][] = [
  ...["fg", "fg-2", "muted"].flatMap((text) => [...SURFACES, "surface-3"].map((on): [string, string] => [text, on])),
  ["fg", "primary-soft"],
  ["fg-2", "primary-soft"],
  ...TONES.flatMap((tone) => ["surface", `${tone}-soft`].map((on): [string, string] => [tone, on])),
  ...["primary", "primary-hover", "danger"].map((fill): [string, string] => ["on-fill", fill]),
];

describe.each([
  ["light", ":root"],
  ["dark", ':root[data-theme="dark"]'],
])("text contrast in the %s theme", (_, selector) => {
  const theme = tokens(selector);
  const surface = color(theme.surface ?? "", [0, 0, 0]);
  it.each(PAIRS)("%s on %s", (text, on) => {
    const [high = 0, low = 0] = [text, on]
      .map((name) => luminance(color(theme[name] ?? "missing", surface)))
      .sort((a, b) => b - a);
    expect((high + 0.05) / (low + 0.05)).toBeGreaterThanOrEqual(4.5);
  });
});
