import assert from "node:assert/strict";
import { test } from "node:test";
import { prosePages, summary } from "../prose.mjs";

const README = `<div align="center">
<picture><source srcset="assets/screenshots/timeline-dark.png"><img src="assets/screenshots/timeline-light.png" alt="A plan"></picture>
</div>

It keeps a plan.

It runs.

## Settings

See [later](#later), the [changelog](CHANGELOG.md), [reports](SECURITY.md#report-it) and [the script](install.sh).

> [!WARNING]
> Mind \`this\`,
> and that.

\`\`\`bash
# not a heading, [nor](a-link)
\`\`\`

<details>
<summary><b>Later</b></summary>

Back up.

</details>
`;
const pages = (readme = README) => {
  const texts = {
    readme,
    changelog: "# Changelog\n\n## 0.2.0\n\nNew.\n",
    security: "# Security\n\n## Report it\n\nHere.\n",
  };
  return Object.fromEntries(prosePages(texts, { base: "/docs/0.2", tag: "v0.2.0" }).map((p) => [p.slug, p]));
};

test("makes a page of each section, and of the parts that have their own", () => {
  const found = pages();
  assert.deepEqual(Object.keys(found), ["index", "settings", "maintenance", "changelog", "security"]);
  assert.match(found.maintenance.body, /## Later\s+Back up\./);
  assert.doesNotMatch(found.maintenance.body, /details|summary/);
});

test("leads links to the pages, and those to other files to the tag on GitHub", () => {
  const { body } = pages().settings;
  assert.match(body, /\[later\]\(\/docs\/0\.2\/maintenance\/#later\)/);
  assert.match(body, /\[changelog\]\(\/docs\/0\.2\/changelog\/\)/);
  assert.match(body, /\[reports\]\(\/docs\/0\.2\/security\/#report-it\)/);
  assert.match(body, /\[the script\]\(https:\/\/github\.com\/[^)]+\/blob\/v0\.2\.0\/install\.sh\)/);
});

test("stops at a link to a part that is not there", () => {
  assert.throws(() => pages(README.replace("#later", "#gone")), /links to #gone, which is nowhere/);
});

test("keeps notes as notes, and code as it is", () => {
  const { body } = pages().settings;
  assert.match(body, /^:::caution\[Warning\]\nMind `this`,\nand that\.\n:::$/m);
  assert.match(body, /^# not a heading, \[nor\]\(a-link\)$/m);
});

test("shows a picture for each theme", () => {
  const { body } = pages().index;
  assert.match(
    body,
    /class="shot dark:sl-hidden" src="\/docs\/0\.2\/assets\/screenshots\/timeline-light\.png" alt="A plan"/,
  );
  assert.match(body, /class="shot light:sl-hidden" src="\/docs\/0\.2\/assets\/screenshots\/timeline-dark\.png"/);
});

test("the description of a page is its first paragraph, without marks, notes and pictures", () => {
  const body =
    ":::danger[Caution]\nIt is new.\n:::\n\n![x](y.webp)\n\nA **task** in a [project](projects.md)\nhas `one` status.\n\nMore.";
  assert.equal(summary(body), "A task in a project has one status.");
  assert.equal(summary("| a |\n| - |"), "");
  assert.equal(summary("one two three", 9), "one two…");
});
