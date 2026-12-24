// Coverage ratchet of the web UI: the line coverage of each top-level folder of apps/web/src/ (and of the files
// directly in it, as "src") must not fall below apps/web/coverage-baseline.json; a folder with no baseline fails.
// Reads coverage/coverage-summary.json, which `vitest run --coverage` writes. With --update, raises the baseline to the
// current coverage; it never lowers it: that is a decision, made by editing the file, with a reason in the commit.
import { readFileSync, writeFileSync } from "node:fs";
import { fileURLToPath } from "node:url";

const root = new URL("../../../apps/web/", import.meta.url);
const baselineUrl = new URL("coverage-baseline.json", root);
const baseline = JSON.parse(readFileSync(baselineUrl, "utf8"));
let summary;
try {
  summary = JSON.parse(readFileSync(new URL("coverage/coverage-summary.json", root), "utf8"));
} catch {
  console.error("No coverage summary: run `vitest run --coverage` first.");
  process.exit(1);
}

const src = fileURLToPath(new URL("src/", root));
const lines = {};
for (const [file, data] of Object.entries(summary)) {
  if (file === "total" || !file.startsWith(src)) continue;
  const parts = file.slice(src.length).split("/");
  const folder = parts.length > 1 ? parts[0] : "src";
  lines[folder] ??= { covered: 0, total: 0 };
  lines[folder].covered += data.lines.covered;
  lines[folder].total += data.lines.total;
}

const now = Object.fromEntries(
  Object.entries(lines)
    .filter(([, l]) => l.total > 0) // a folder of types only has no lines to cover
    .map(([folder, l]) => [folder, Math.floor((l.covered / l.total) * 10_000) / 100]),
);
let failed = false; // below its floor, or no floor
let fell = false; // below its floor
let rose = false;
for (const [folder, percent] of Object.entries(now)) {
  const floor = baseline.linesPercent[folder];
  if (floor === undefined) {
    console.error(
      `${folder.padEnd(9)} ${percent.toFixed(2).padStart(6)} % of lines; no baseline: add it to coverage-baseline.json`,
    );
    failed = true;
    continue;
  }
  const verdict = percent < floor ? "BELOW the baseline" : percent > floor ? "above the baseline" : "at the baseline";
  console.log(
    `${folder.padEnd(9)} ${percent.toFixed(2).padStart(6)} % of lines; baseline ${floor.toFixed(2)} % (${verdict})`,
  );
  if (percent < floor) failed = fell = true;
  if (percent > floor) rose = true;
}

if (process.argv.includes("--update") && !fell) {
  writeFileSync(baselineUrl, `${JSON.stringify({ ...baseline, linesPercent: now }, null, 2)}\n`);
  console.log("Baseline updated.");
} else if (failed) {
  console.error(
    "Line coverage fell below the baseline: add tests, or lower coverage-baseline.json by hand and say why in the commit.",
  );
  process.exit(1);
} else if (rose) {
  console.log("Coverage rose: run `pnpm run coverage:update` and commit the new baseline.");
}
