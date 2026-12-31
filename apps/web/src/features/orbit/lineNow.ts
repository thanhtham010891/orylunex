export const linesOf = (text: string) => text.split(/\r?\n/);

/** Where a line of `before` (counted from 1) is in `now`, a text edited from it; null when it was changed or is gone. */
export function lineNow(before: string, now: string, line: number): number | null {
  if (before === now) return line;
  const [a, b] = [linesOf(before), linesOf(now)];
  const wanted = a[line - 1];
  if (a.slice(0, line).every((text, i) => text === b[i])) return line;
  const moved = b.length - a.length;
  if (a.slice(line - 1).every((text, i) => text === b[line - 1 + moved + i])) return line + moved;
  const found = b.flatMap((text, i) => (text === wanted ? [i + 1] : []));
  return found.length === 1 ? (found[0] ?? null) : null;
}
