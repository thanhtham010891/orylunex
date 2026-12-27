/** Lines of two texts next to each other: only before, only after, or in both. `skipped`: how many in both are left out. */
export interface DiffRow {
  kind: "removed" | "added" | "same" | "skipped";
  text: string;
  count: number;
}

export interface LineDiff {
  rows: DiffRow[];
  /** Too many lines to compare: all between the first and the last change is told as replaced. */
  replaced: boolean;
}

const MOST_PAIRS = 4_000_000;
/** The unchanged lines shown on each side of a change. */
const AROUND = 1;

const row = (kind: DiffRow["kind"]) => (text: string) => ({ kind, text, count: 1 });

/** The lines of `a` and `b` in one list, by their longest common part. */
function align(a: string[], b: string[]): DiffRow[] {
  const width = b.length + 1;
  // The length of the longest common part of a[i…] and b[j…].
  const longest = new Uint32Array((a.length + 1) * width);
  const at = (i: number, j: number) => longest[i * width + j] ?? 0;
  for (let i = a.length - 1; i >= 0; i--)
    for (let j = b.length - 1; j >= 0; j--)
      longest[i * width + j] = a[i] === b[j] ? at(i + 1, j + 1) + 1 : Math.max(at(i + 1, j), at(i, j + 1));
  const rows: DiffRow[] = [];
  let [i, j] = [0, 0];
  while (i < a.length || j < b.length) {
    const [old, now] = [a[i], b[j]];
    if (old !== undefined && old === now) {
      rows.push(row("same")(old));
      i++;
      j++;
    } else if (old !== undefined && (now === undefined || at(i + 1, j) >= at(i, j + 1))) {
      rows.push(row("removed")(old));
      i++;
    } else {
      rows.push(row("added")(now ?? ""));
      j++;
    }
  }
  return rows;
}

/**
 * What changes between two texts, line by line, with a line around each change and how many are left out between them.
 * Null when that would say less than the two texts: nothing in common, or no line that differs.
 */
export function lineDiff(before: string, after: string): LineDiff | null {
  const [a, b] = [before.split(/\r?\n/), after.split(/\r?\n/)];
  let start = 0;
  while (start < a.length && start < b.length && a[start] === b[start]) start++;
  let end = 0;
  while (end < a.length - start && end < b.length - start && a[a.length - 1 - end] === b[b.length - 1 - end]) end++;
  const [old, now] = [a.slice(start, a.length - end), b.slice(start, b.length - end)];
  const replaced = old.length * now.length > MOST_PAIRS;
  const rows = [
    ...a.slice(0, start).map(row("same")),
    ...(replaced ? [...old.map(row("removed")), ...now.map(row("added"))] : align(old, now)),
    ...a.slice(a.length - end).map(row("same")),
  ];
  const changed = rows.flatMap((r, i) => (r.kind === "same" ? [] : [i]));
  if (!changed.length || !rows.some((r) => r.kind === "same" && r.text.trim())) return null;

  const near = new Set(changed.flatMap((i) => Array.from({ length: 2 * AROUND + 1 }, (_, n) => i - AROUND + n)));
  const shown: DiffRow[] = [];
  rows.forEach((r, i) => {
    const last = shown.at(-1);
    if (near.has(i)) shown.push(r);
    else if (last?.kind === "skipped") last.count++;
    else shown.push({ kind: "skipped", text: "", count: 1 });
  });
  return { rows: shown, replaced };
}

const squeezed = (text: string) => text.replace(/\s+/g, " ").trim();

/** The changed lines that differ from one of the other side by their white space only: it has to be named. */
export function differBySpaces(rows: DiffRow[]): Set<string> {
  const of = (kind: DiffRow["kind"]) => new Set(rows.filter((r) => r.kind === kind).map((r) => squeezed(r.text)));
  const added = of("added");
  const both = new Set([...of("removed")].filter((text) => added.has(text)));
  return new Set(rows.map((r) => r.text).filter((text) => both.has(squeezed(text))));
}
