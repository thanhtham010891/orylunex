import { useMemo, useState } from "react";
import { plural } from "../lib/format";
import { Collapsible } from "./Collapsible";
import { Markdown } from "./Markdown";
import { allShown, codeOf, visible } from "../lib/allShown";
import { type DiffRow, differBySpaces, type LineDiff, lineDiff } from "../lib/lineDiff";

interface Versions {
  before: string;
  after: string;
  labels: [string, string];
  /** What the lines that change are said to be. */
  title?: string;
}

/** How many lines show at once: tens of thousands would hold the page up for seconds. */
const SHOWN = 300;

/** Two versions of a description: the lines that change, then both in full, closed. Both at once when they have no line
 * in common. */
export function BeforeAfter(versions: Versions) {
  const { before, after, title = "What changes in the description" } = versions;
  const diff = useMemo(() => lineDiff(before, after), [before, after]);
  const only = before !== after && before.replaceAll("\r\n", "\n") === after.replaceAll("\r\n", "\n");
  const endings = only || before.includes("\r\n") !== after.includes("\r\n");
  return (
    <div className="grid gap-2">
      {endings && <p className="text-xs text-muted">The line endings change too (CRLF or LF).</p>}
      {diff ? (
        <>
          <DiffLines {...diff} title={title} />
          <details>
            <summary className="cursor-pointer text-xs font-medium text-primary">Both texts in full</summary>
            <div className="mt-2">
              <SideBySide {...versions} />
            </div>
          </details>
        </>
      ) : (
        <SideBySide {...versions} />
      )}
    </div>
  );
}

/** Lines with what happens to each, folded when there are many. */
export function DiffLines({ rows, replaced, title }: LineDiff & { title: string }) {
  const [all, setAll] = useState(false);
  const spaced = useMemo(() => differBySpaces(rows), [rows]);
  const left = rows.length - SHOWN;
  return (
    <div className="min-w-0 rounded-lg border border-line bg-surface-2 px-3 py-2">
      <p className="mb-1 text-xs font-medium text-muted">{title}</p>
      {replaced && (
        <p className="mb-1 text-warning">
          Too long to compare line by line: all between the first and the last change shows as replaced.
        </p>
      )}
      <Collapsible counted>
        {(all ? rows : rows.slice(0, SHOWN)).map((r, i) => (
          <Line key={i} {...r} spaced={spaced.has(r.text)} />
        ))}
      </Collapsible>
      {left > 0 && !all && (
        <button
          type="button"
          className="mt-1 cursor-pointer text-xs font-medium text-primary hover:underline"
          onClick={() => setAll(true)}
        >
          {plural(left, "more line")} not shown: show them
        </button>
      )}
    </div>
  );
}

const LINES = {
  removed: { as: "del", mark: "−", look: "bg-danger-soft text-danger no-underline" },
  added: { as: "ins", mark: "+", look: "bg-success-soft text-success no-underline" },
  same: { as: "p", mark: "", look: "text-fg-2" },
} as const;

/** A line as it was written, its marks of markdown included. `spaced`: its white space is what changes, and is named. */
function Line({ kind, text, count, spaced }: DiffRow & { spaced: boolean }) {
  if (kind === "skipped") return <p className="px-1 text-xs text-muted">… {plural(count, "line")} unchanged</p>;
  const { as: Tag, mark, look } = LINES[kind];
  // A carriage return inside a line shows as nothing, and joins the words around it.
  const told = visible(text).replace(spaced && kind !== "same" ? /[^\S ]| +$/g : /\r/g, (c) =>
    [...c].map(codeOf).join(""),
  );
  return (
    <Tag className={`flex min-h-5 gap-2 px-1 ${look}`}>
      <span className="w-2 shrink-0 select-none">{mark}</span>
      <span className="min-w-0 break-words whitespace-pre-wrap">{told}</span>
    </Tag>
  );
}

/** Two versions of a description, side by side where there is room. */
function SideBySide({ before, after, labels }: Versions) {
  return (
    <div className="grid gap-2 sm:grid-cols-2">
      {[before, after].map((text, i) => (
        <Version key={labels[i]} text={text} label={labels[i] ?? ""} />
      ))}
    </div>
  );
}

/** One version of a description, alone: when the other one is not known. */
export function Version({ text, label }: { text: string; label: string }) {
  return (
    <div className="min-w-0 rounded-lg border border-line bg-surface-2 px-3 py-2">
      <p className="mb-1 text-xs font-medium text-muted">{label}</p>
      <Collapsible compact counted>
        {text ? <Markdown text={text} plugin={allShown} /> : <p className="text-muted">Empty</p>}
      </Collapsible>
    </div>
  );
}
