import assert from "node:assert/strict";
import { mkdirSync, mkdtempSync, rmSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { brokenLinks } from "../links.mjs";

test("names each link to a page, a part or a place that is not there", (t) => {
  const dist = mkdtempSync(join(tmpdir(), "orylunex-site-"));
  t.after(() => rmSync(dist, { recursive: true }));
  mkdirSync(join(dist, "a"));
  writeFileSync(
    join(dist, "a/index.html"),
    '<h2 id="here">A</h2><a href="#here">ok</a><a href="https://example.com/x">ok</a>',
  );
  writeFileSync(
    join(dist, "index.html"),
    ["/site/a/", "/site/a/#here", "/site/a/#gone", "/site/b/", "/a/", "gone.md", "mailto:a@example.com"]
      .map((to) => `<a href="${to}">x</a>`)
      .join(""),
  );
  assert.deepEqual(brokenLinks(dist, "/site"), [
    "index.html: /a/ is outside the site",
    "index.html: /site/a/#gone has no such part",
    "index.html: /site/b/",
    "index.html: gone.md is relative",
  ]);
});
