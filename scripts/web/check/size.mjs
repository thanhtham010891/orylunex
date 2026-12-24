// Size budget of the web UI: the JavaScript (gzip) a first visit to `/` loads. Reads Vite's build manifest: the entry
// chunk and every chunk it imports statically (lazy chunks are left out). Fails when the total is over the budget in
// apps/web/size-budget.json. Raising the budget is a decision: say why in the commit.
import { readFileSync } from "node:fs";
import { gzipSync } from "node:zlib";

const out = new URL("../../../apps/server/src/orylunex/static/", import.meta.url);
const budget = JSON.parse(readFileSync(new URL("../../../apps/web/size-budget.json", import.meta.url), "utf8"));
let manifest;
try {
  manifest = JSON.parse(readFileSync(new URL(".vite/manifest.json", out), "utf8"));
} catch {
  console.error("No build manifest: run `pnpm run build` first.");
  process.exit(1);
}

const entries = Object.keys(manifest).filter((key) => manifest[key].isEntry);
const seen = new Set();
const visit = (key) => {
  if (seen.has(key)) return;
  seen.add(key);
  for (const imported of manifest[key].imports ?? []) visit(imported);
};
entries.forEach(visit);

let total = 0;
for (const key of seen) {
  const file = manifest[key].file;
  if (!file.endsWith(".js")) continue;
  const size = gzipSync(readFileSync(new URL(file, out)), { level: 9 }).length;
  total += size;
  console.log(`${(size / 1000).toFixed(1).padStart(8)} kB  ${file}`);
}
const kB = (n) => `${(n / 1000).toFixed(1)} kB`;
console.log(
  `${kB(total).padStart(11)}  JavaScript of the first visit (gzip); budget ${kB(budget.firstVisitJsGzipBytes)}`,
);
if (total > budget.firstVisitJsGzipBytes) {
  console.error("Over the size budget. Make it smaller, or raise apps/web/size-budget.json and say why in the commit.");
  process.exit(1);
}
