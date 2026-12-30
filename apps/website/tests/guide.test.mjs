import assert from "node:assert/strict";
import { test } from "node:test";
import { guidePages } from "../guide.mjs";

const guide = (files, pages) => ({ files, order: [{ label: "Start here", pages }] });
const tasks = `---
title: Tasks
sidebar: Work
---

## Files

See [links](links.md#two-ways), the [changelog](/changelog/) and ![A task](images/task-light.webp).
\`\`\`text
[as it is](links.md)
\`\`\`
`;
const cut = [
  { slug: "tasks", title: "Old", body: "" },
  { slug: "help", title: "Help", body: "" },
  { slug: "changelog", title: "Changelog", body: "[one](/d/tasks/#files) [two](/d/tasks/#gone)" },
];

test("the guide takes the place of the README's pages, and its links lead to pages", () => {
  const { prose, groups } = guidePages(guide({ tasks }, ["tasks"]), cut, "/d");
  assert.deepEqual([prose.length, groups[0].pages[0].title, groups[0].pages[0].menu], [2, "Tasks", "Work"]);
  const { body } = prose[0];
  assert.match(body, /\[links\]\(\/d\/links\/#two-ways\), the \[changelog\]\(\/d\/changelog\/\)/);
  assert.match(body, /src="\/d\/guide\/task-light\.webp".*src="\/d\/guide\/task-dark\.webp"/);
  assert.match(body, /^\[as it is\]\(links\.md\)$/m);
});

test("a link to a part the guide does not have leads to its page", () => {
  const { prose } = guidePages(guide({ tasks }, ["tasks"]), cut, "/d");
  assert.equal(prose[1].body, "[one](/d/tasks/#files) [two](/d/tasks/)");
});

test("every page is in the menu, and the menu names pages only", () => {
  assert.throws(() => guidePages(guide({ tasks }, []), cut, "/d"), /Not in guide\/order\.json: tasks/);
  assert.throws(() => guidePages(guide({ tasks }, ["tasks", "gone"]), cut, "/d"), /names gone, which is no page/);
});

test("a version without a guide keeps the pages of its README", () => {
  const { prose, groups } = guidePages(undefined, cut, "/d");
  assert.deepEqual([prose, groups[0].pages.map((p) => p.slug)], [cut, ["tasks", "help"]]);
});
