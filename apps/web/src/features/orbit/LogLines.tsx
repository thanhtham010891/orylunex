import { Fragment, memo, type RefObject, useLayoutEffect, useRef, useState } from "react";
import { clock, iso, newDay } from "./logText";
import type { LogLine, LogPage, LogRun } from "./types";
import { type LogFilter, useEarlierLines } from "./useOrbitLog";

const NEAR_THE_END = 40;
/** Characters of a step that two lines hold, about: more of them are folded. */
const TWO_LINES = 160;

interface LinesProps {
  part: { project: number; run: string; filter: LogFilter };
  run: LogRun;
  page: LogPage;
  /** The line to begin at, and the keyboard with it: its button is gone. -1: at the end. */
  goTo: number | null;
  following: RefObject<boolean>;
  onTask: (task: number, place: number) => void;
}

/** The lines of a run in a box of their own, which stays at its end until somebody reads further up. */
export function LogLines({ part, run, page, goTo, following, onTask }: LinesProps) {
  const box = useRef<HTMLDivElement>(null);
  const before = useRef<{ start: number; height: number } | null>(null);
  const earlier = useEarlierLines(part);
  const { filter } = part;

  // It follows what comes, as long as its end is in sight; earlier lines leave the reader where they are.
  useLayoutEffect(() => {
    const at = box.current;
    if (!at) return;
    const last = before.current;
    if (!last) {
      const line = goTo === null ? null : at.querySelector<HTMLElement>(`[data-place="${goTo}"]`);
      following.current = !line;
      if (goTo !== null) at.focus({ preventScroll: true });
      if (line) at.scrollTop = line.offsetTop - at.clientHeight / 2;
    } else if (page.start < last.start) at.scrollTop += at.scrollHeight - last.height;
    if (following.current) at.scrollTop = at.scrollHeight;
    before.current = { start: page.start, height: at.scrollHeight };
  }, [page, goTo, following]);

  function showEarlier() {
    if (earlier.isPending) return;
    following.current = false;
    earlier.mutate(undefined, { onSuccess: () => box.current?.focus({ preventScroll: true }) });
  }

  return (
    <div
      ref={box}
      role="log"
      aria-label="Log of orbit"
      aria-live="off"
      tabIndex={0}
      onScroll={({ currentTarget: at }) => {
        following.current = at.scrollHeight - at.scrollTop - at.clientHeight < NEAR_THE_END;
      }}
      className="relative max-h-[65vh] overflow-y-auto overscroll-contain py-1.5 text-[13px] [overflow-anchor:none]"
    >
      {page.earlier && (
        <div className="px-4 pb-1.5">
          <button type="button" className="btn btn-sm" aria-disabled={earlier.isPending} onClick={showEarlier}>
            Show earlier lines
          </button>
          {earlier.isError && <span className="ml-2 text-danger">They could not be read. Try again.</span>}
        </div>
      )}
      {page.lines.length === 0 && !page.earlier && (
        <p className="px-4 py-2 text-muted">
          {filter.errors ? "No errors." : filter.task === undefined ? "Nothing yet." : "Nothing about it in this run."}
        </p>
      )}
      {page.lines.map((line, index) => {
        const date = newDay(page.lines, index, run);
        return (
          <Fragment key={line.place}>
            {date && <p className="px-4 pt-2.5 pb-1 text-xs font-medium text-muted">{date}</p>}
            <Line line={line} onTask={onTask} />
          </Fragment>
        );
      })}
    </div>
  );
}

const Line = /* @__PURE__ */ memo(function Line({ line, onTask }: { line: LogLine; onTask: LinesProps["onTask"] }) {
  const { at, who, task, text, then, bad, step, failed, how } = line;
  return (
    <div
      data-place={line.place}
      className={`grid grid-cols-[4rem_minmax(0,7rem)_3rem_minmax(0,1fr)] items-baseline gap-x-2.5 px-4 py-1 max-sm:grid-cols-[4rem_minmax(0,1fr)_auto] ${bad ? "bg-danger-soft" : ""}`}
    >
      <time dateTime={iso(at)} className="font-mono text-xs text-muted tabular-nums">
        {clock(at)}
      </time>
      <span className={`truncate ${who ? "font-medium" : "text-muted"}`}>{who || "orbit"}</span>
      {typeof task !== "number" ? (
        <span />
      ) : (
        <button
          type="button"
          className="cursor-pointer text-left font-mono text-xs text-primary tabular-nums hover:underline"
          title="Show only this task"
          onClick={() => onTask(task, line.place)}
        >
          #{task}
        </button>
      )}
      <div
        className={`min-w-0 break-words whitespace-pre-wrap max-sm:col-span-3 ${bad ? "text-danger" : step ? "text-fg-2" : ""} ${step ? "font-mono text-xs" : ""}`}
      >
        {bad && <span className="sr-only">Error: </span>}
        {step && (text.length > TWO_LINES || text.includes("\n")) ? <Folded text={text} /> : text}
        {failed && <span className="block font-sans text-muted">Did not work{how && `: ${how}`}</span>}
        {then && <span className="block text-xs text-fg-2">{then}</span>}
      </div>
    </div>
  );
});

/** A long step: two lines of it, and all once it is clicked. */
function Folded({ text }: { text: string }) {
  const [open, setOpen] = useState(false);
  return (
    <button
      type="button"
      aria-expanded={open}
      title={open ? undefined : "Show all of it"}
      className={`w-full cursor-pointer text-left break-words whitespace-pre-wrap hover:text-fg select-text ${open ? "" : "line-clamp-2"}`}
      onClick={() => {
        if (!getSelection()?.toString()) setOpen(!open); // else a part of it was marked, to be copied
      }}
    >
      {text}
    </button>
  );
}
