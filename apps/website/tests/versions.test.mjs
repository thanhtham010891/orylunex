import assert from "node:assert/strict";
import { test } from "node:test";
import { newestOfEachLine } from "../versions.mjs";

test("takes the newest release of each line, the newest line first", () => {
  const found = newestOfEachLine(["v0.2.0", "v0.10.0", "v0.2.10", "v0.2.9", "v0.1.1"]);
  assert.deepEqual(
    found.map((v) => [v.line, v.tag, v.version]),
    [
      ["0.10", "v0.10.0", "0.10.0"],
      ["0.2", "v0.2.10", "0.2.10"],
      ["0.1", "v0.1.1", "0.1.1"],
    ],
  );
});

test("an old line has its guide from just before the next line began", () => {
  const found = newestOfEachLine(["v0.3.1", "v0.1.1", "v0.3.0", "v0.2.0", "v0.2.1"]);
  assert.deepEqual(
    found.map((v) => [v.tag, v.guideAt]),
    [
      ["v0.3.1", undefined],
      ["v0.2.1", "v0.3.0^"],
      ["v0.1.1", "v0.2.0^"],
    ],
  );
});

test("leaves out what is no release, and stops when nothing is left", () => {
  assert.equal(newestOfEachLine(["v1.0.0-rc1", "v0.2.0", "nightly"])[0].tag, "v0.2.0");
  assert.throws(() => newestOfEachLine(["v1.0.0-rc1"]), /no released version/);
});
