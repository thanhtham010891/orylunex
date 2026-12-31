import { lineDiff } from "../../shared/lib/lineDiff";
import { type ConflictRow, preview } from "../../shared/ui/ConflictDialog";
import { linesOf } from "./lineNow";

const SHOWN = 600;

/** The lines that only one of the two texts has: what each would lose. */
export function conflictRows(mine: string, theirs: string): ConflictRow[] {
  if (mine === theirs) return [];
  const rows = lineDiff(theirs, mine)?.rows;
  if (rows && rows.every((r) => r.kind === "same" || r.kind === "skipped" || !r.text.trim())) {
    const size = (text: string) => `${linesOf(text).length} lines`;
    return [{ field: "Only empty lines differ", mine: size(mine), theirs: size(theirs) }];
  }
  const only = (kind: "added" | "removed", whole: string) =>
    preview(rows ? rows.flatMap((r) => (r.kind === kind ? [r.text] : [])).join("\n") : whole, "—", SHOWN);
  return [{ field: rows ? "Lines that differ" : "Text", mine: only("added", mine), theirs: only("removed", theirs) }];
}
