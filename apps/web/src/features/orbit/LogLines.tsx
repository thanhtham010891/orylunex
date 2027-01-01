import { Fragment, memo, type ReactNode, type RefObject, useMemo, useRef, useState } from "react";
import { plural } from "../../shared/lib/format";
import { Icon } from "../../shared/ui/Icon";
import { useNamedTasks } from "../tasks";
import { type LogEntry, logEntries, type LogSession, sessionKeys } from "./logEntries";
import { clock, iso, newDay, shortClock } from "./logText";
import type { LogLine, LogPage, LogRun } from "./types";
import { type LogFilter, useEarlierLines } from "./useOrbitLog";

/** Characters of a step that two lines hold, about: more of them are folded. */
const TWO_LINES = 160;
const STEPS_FIRST = 5;

interface LinesProps {
  part: { project: number; run: string; filter: LogFilter };
  run: LogRun;
  page: LogPage;
  /** The run goes on. */
  live: boolean;
  /** Whether the oldest lines may leave the page as new ones come: not once somebody asked for them. */
  following: RefObject<boolean>;
  onTask: (task: number) => void;
}

/** The lines of a run, the newest first: those of a session under one head, which opens them. */
export function LogLines({ part, run, page, live, following, onTask }: LinesProps) {
  const list = useRef<HTMLOListElement>(null);
  const earlier = useEarlierLines(part);
  const { filter } = part;
  const entries = useMemo<LogEntry[]>(
    () =>
      filter.errors
        ? page.lines.map((line) => ({ kind: "line" as const, place: line.place, at: line.at, line })).reverse()
        : logEntries(page.lines),
    [page.lines, filter.errors],
  );
  const [keys, setKeys] = useState(() => sessionKeys(entries, new Map()));
  const keysNow = useMemo(() => sessionKeys(entries, keys), [entries, keys]);
  if (keysNow !== keys) setKeys(keysNow);
  const named = useNamedTasks(entries.flatMap((e) => (taskOf(e) === undefined ? [] : [`#${taskOf(e)}`])));
  const newest = entries.find((e) => e.kind === "session");

  function showEarlier() {
    if (earlier.isPending) return;
    following.current = false;
    earlier.mutate(undefined, { onSuccess: () => list.current?.focus({ preventScroll: true }) });
  }

  return (
    <>
      {entries.length === 0 && !page.earlier && (
        <p className="border-t border-line py-3 text-[13px] text-muted">
          {filter.errors ? "No errors." : filter.task === undefined ? "Nothing yet." : "Nothing about it in this run."}
        </p>
      )}
      <ol ref={list} tabIndex={-1} aria-label="Log of orbit" className="text-sm outline-none">
        {entries.map((entry, index) => {
          const date = newDay(entries[index - 1]?.at ?? run.at, entry.at);
          const task = taskOf(entry);
          const name = task === undefined ? null : named(task);
          return (
            <Fragment key={`${entry.kind} ${keysNow.get(entry.place) ?? entry.place}`}>
              {date && <li className="border-t border-line pt-3 pb-1 text-xs font-medium text-muted">{date}</li>}
              {entry.kind === "line" ? (
                <Alone line={entry.line} name={name} by={run.by} />
              ) : (
                <Session
                  session={entry}
                  name={name}
                  begun={live && entry === newest && !entry.end}
                  live={live}
                  onTask={onTask}
                  onRead={() => {
                    following.current = false;
                  }}
                />
              )}
            </Fragment>
          );
        })}
      </ol>
      {page.earlier && (
        <div className="border-t border-line py-3">
          <button type="button" className="btn btn-sm" aria-disabled={earlier.isPending} onClick={showEarlier}>
            Show earlier lines
          </button>
          {earlier.isError && <span className="ml-2 text-[13px] text-danger">They could not be read. Try again.</span>}
        </div>
      )}
    </>
  );
}

const taskOf = (entry: LogEntry) => (entry.kind === "line" ? (entry.line.task ?? undefined) : entry.task);

const Time = ({ at }: { at: number }) => (
  <time dateTime={iso(at)} title={clock(at)} className="text-[13px] whitespace-nowrap text-muted tabular-nums">
    {shortClock(at)}
  </time>
);
const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

/** What orbit says of itself, or what somebody did with it. */
function Alone({ line, name, by }: { line: LogLine; name: ReactNode; by: string }) {
  const { at, who, text, then, bad, step, failed, how } = line;
  return (
    <li
      data-place={line.place}
      className="grid grid-cols-[14px_4.25rem_minmax(0,1fr)] items-baseline gap-x-2.5 border-t border-line px-1 py-3"
    >
      <span />
      <Time at={at} />
      <div className={`min-w-0 break-words whitespace-pre-wrap ${bad ? "text-danger" : ""}`}>
        {bad && <span className="sr-only">Error: </span>}
        {who && <b className="font-semibold">{who} </b>}
        <span className={step ? "font-mono text-xs" : ""}>
          {who && who === by && text === "starts" ? "started orbit" : who ? text : capital(text)}
        </span>
        {/* The text of orbit itself names its task already. */}
        {who && name && <span className="text-fg-2"> · {name}</span>}
        {failed && <Failed how={how} />}
        {then && <span className="block text-[13px] text-fg-2">{then}</span>}
      </div>
    </li>
  );
}

interface SessionProps {
  session: LogSession;
  name: ReactNode;
  /** Open at first. */
  begun: boolean;
  live: boolean;
  onTask: (task: number) => void;
  /** Somebody opened it to read. */
  onRead: () => void;
}

function Session({ session, name, begun, live, onTask, onRead }: SessionProps) {
  const { who, task, at, lines, end, bad } = session;
  const [open, setOpen] = useState(begun);
  const [all, setAll] = useState(false);
  const count = lines.filter((l) => l.step).length;
  const inside = lines.filter((l) => l.text !== "starts" && (l !== end || l.bad)).reverse();
  const shown = all ? inside : inside.slice(0, STEPS_FIRST);
  const minutes = end ? Math.round((end.at - at) / 60) : 0;
  const took = end ? (minutes ? `${minutes} min` : "under 1 min") : live ? "now" : "";
  const result = end && !end.bad ? end.text.replace(/^ended:? ?/, "") : "";
  return (
    <li data-place={session.place} className="border-t border-line">
      <div className="relative grid grid-cols-[14px_4.25rem_9rem_minmax(0,1fr)_auto] items-baseline gap-x-2.5 px-1 py-3 hover:bg-surface-2 max-sm:grid-cols-[14px_4.25rem_minmax(0,1fr)_auto]">
        <Icon
          name="chevronRight"
          className={`size-3.5 self-center text-muted transition-transform ${open ? "rotate-90" : ""}`}
        />
        <Time at={at} />
        {/* The whole row opens it, but for the link to its task. */}
        <button
          type="button"
          aria-expanded={open}
          aria-label={`Session of ${who}, ${clock(at)}`}
          onClick={() => {
            if (!open) onRead();
            setOpen(!open);
          }}
          className="min-w-0 cursor-pointer truncate text-left font-semibold after:absolute after:inset-0"
        >
          {who}
        </button>
        <span className="min-w-0 break-words max-sm:col-start-3 max-sm:col-end-5 max-sm:row-start-2 [&_a]:relative">
          {bad && (
            <span className="font-medium text-danger">
              <span className="sr-only">Error: </span>
              {capital(bad.text.replace(/^ended: /, ""))}{" "}
            </span>
          )}
          {task === undefined ? "Leads the team" : name}
          {result && <span className="text-muted"> · {result}</span>}
        </span>
        <span className="text-[13px] whitespace-nowrap text-muted max-sm:col-start-4 max-sm:row-start-1">
          {[plural(count, "step"), took].filter(Boolean).join(", ")}
        </span>
      </div>
      {open && (
        <div className="pb-4 pl-[6.5rem] max-sm:pl-6">
          <ol aria-label={`Steps of ${who}`}>
            {shown.map((line) => (
              <Step key={line.place} line={line} />
            ))}
          </ol>
          <p className="mt-1.5 flex flex-wrap gap-x-5 gap-y-1 text-[13px]">
            {inside.length > shown.length && (
              <button
                type="button"
                className="cursor-pointer font-medium text-primary hover:underline"
                onClick={() => {
                  onRead();
                  setAll(true);
                }}
              >
                {plural(inside.length - shown.length, "earlier step")}
              </button>
            )}
            {task !== undefined && (
              <button
                type="button"
                className="cursor-pointer font-medium text-primary hover:underline"
                onClick={() => onTask(task)}
              >
                Only this task
              </button>
            )}
          </p>
        </div>
      )}
    </li>
  );
}

const Failed = ({ how }: { how: string }) => (
  <span className="block font-sans text-[13px] text-muted">Did not work{how && `: ${how}`}</span>
);

const Step = /* @__PURE__ */ memo(function Step({ line }: { line: LogLine }) {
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
