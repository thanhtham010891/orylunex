import assert from "node:assert/strict";
import { test } from "node:test";
import { plan } from "../finish.mjs";

test("the plan is the one of the screenshots", () => {
  const p = plan();
  assert.deepEqual([p.live, p.path, p.conflicts, p.question], ["Jan 11", "32 days", 0, ""]);
  assert.deepEqual([p.design, p.build, p.test], ["Dec 16 – Dec 23", "Dec 25 – Jan 4", "Jan 5 – Jan 9"]);
});

test("a longer task conflicts with the next until those that follow are moved", () => {
  const late = plan(3);
  assert.deepEqual([late.live, late.path, late.conflicts, late.build], ["Jan 11", "35 days", 1, "Dec 25 – Jan 7"]);
  assert.match(late.question, /due 3 working days later\. 3 tasks wait for it: move them by 3 working days too\?/);
  const moved = plan(3, 3);
  assert.deepEqual([moved.live, moved.before, moved.conflicts, moved.question], ["Jan 14", "Jan 11", 0, ""]);
  assert.equal(moved.test, "Jan 8 – Jan 12");
});

test("a shorter task makes no conflict, and leaves the others less room", () => {
  const early = plan(-1);
  assert.deepEqual([early.path, early.conflicts, early.slack[0].days], ["31 days", 0, 9]);
  assert.match(early.question, /due 1 working day earlier/);
});
