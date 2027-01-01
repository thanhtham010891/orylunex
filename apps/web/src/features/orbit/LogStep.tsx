import { memo, useState } from "react";
import { clock, iso } from "./logText";
import type { LogLine } from "./types";

/** Characters of a step that two lines hold, about: more of them are folded. */
const TWO_LINES = 160;

/** Opens the whole log of a task: what led to an error, too. */
export const OnlyTask = ({ task, onTask }: { task: number; onTask: (task: number) => void }) => (
  <button
    type="button"
    className="block w-fit cursor-pointer text-[13px] font-medium text-primary hover:underline"
    onClick={() => onTask(task)}
  >
    Only this task
  </button>
);

export const Failed = ({ how }: { how: string }) => (
  <span className="block font-sans text-[13px] text-muted">Did not work{how && `: ${how}`}</span>
);

export const Step = /* @__PURE__ */ memo(function Step({ line }: { line: LogLine }) {
  const { at, text, then, bad, step, failed, how } = line;
  return (
    <li
      data-place={line.place}
      className="grid grid-cols-[4rem_minmax(0,1fr)] items-baseline gap-x-2.5 py-0.5 text-[13px] max-sm:grid-cols-1"
    >
      <time dateTime={iso(at)} className="font-mono text-xs text-muted tabular-nums">
        {clock(at)}
      </time>
      <div
        className={`min-w-0 break-words whitespace-pre-wrap ${bad ? "text-danger" : "text-fg-2"} ${step ? "font-mono text-xs" : ""}`}
      >
        {bad && <span className="sr-only">Error: </span>}
        {step && (text.length > TWO_LINES || text.includes("\n")) ? <Folded text={text} /> : text}
        {failed && <Failed how={how} />}
        {then && <span className="block text-xs text-fg-2">{then}</span>}
      </div>
    </li>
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
