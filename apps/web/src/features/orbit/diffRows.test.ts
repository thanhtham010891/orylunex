import { expect, it } from "vitest";
import { diffRows } from "./diffRows";

const kinds = (text: string) => diffRows(text).map((r) => `${r.kind} ${r.text}`);

it("reads the lines of a diff, and takes none inside a file for a header", () => {
  const text = [
    "diff --git a/x.sql b/x.sql",
    "index 1..2 100644",
    "--- a/x.sql",
    "+++ b/x.sql",
    "@@ -1,2 +1,2 @@",
    " same",
    "--- a comment",
    "+++ i",
    "\\ No newline at end of file",
    "diff --git a/y b/y",
    "Binary files a/y and b/y differ",
    "",
  ].join("\n");
  expect(kinds(text)).toEqual([
    "same diff --git a/x.sql b/x.sql",
    "same @@ -1,2 +1,2 @@",
    "same same",
    "removed -- a comment",
    "added ++ i",
    "same  No newline at end of file",
    "same diff --git a/y b/y",
    "same Binary files a/y and b/y differ",
  ]);
});
