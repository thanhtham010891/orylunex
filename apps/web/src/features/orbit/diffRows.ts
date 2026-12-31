import type { DiffRow } from "../../shared/lib/lineDiff";

/** The lines of a diff as git writes it, each with what happens to it. Only inside a hunk does the first character say so:
 * a line that says `-- x` and is removed is no header. */
export function diffRows(text: string): DiffRow[] {
  const rows: DiffRow[] = [];
  const add = (kind: DiffRow["kind"], line: string) => rows.push({ kind, text: line, count: 1 });
  let inside = false;
  for (const line of text.split("\n")) {
    if (line.startsWith("@@")) {
      inside = true;
      add("same", line);
    } else if (inside && /^[-+ \\]/.test(line)) {
      add(line.startsWith("-") ? "removed" : line.startsWith("+") ? "added" : "same", line.slice(1));
    } else {
      inside = false;
      // The names are in the line before, or above the whole.
      if (line && !/^(index |--- |\+\+\+ )/.test(line)) add("same", line);
    }
  }
  return rows;
}
