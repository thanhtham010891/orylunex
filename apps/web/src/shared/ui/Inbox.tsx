import { type ReactNode, useLayoutEffect, useRef, useState } from "react";
import { formatDateTime, formatDay, formatTime } from "../lib/format";
import { browserTimeZone, dateIn } from "../lib/orgDate";

/** One thing that waits for an answer. */
export interface InboxItem {
  key: string;
  /** What it is, in a word. */
  kind: string;
  /** Since when it waits. */
  at: string;
  title: string;
  /** It no longer waits: it stays in the list, and says what became of it. */
  gone: boolean;
  pane: ReactNode;
}

/** Some of what waits, as the feature that knows it reads it. `below`: for the end of the list. */
export interface InboxSource {
  what: string;
  isLoading: boolean;
  error: unknown;
  items: InboxItem[];
  /** How many more wait that are not loaded. */
  more?: number;
  below?: ReactNode;
}

/**
 * What waits, as a list beside the one that is open; on a phone, one or the other. One that was opened stays as it was
 * left, with what was written in it, while others are looked at. `more`: how many
 * wait that are not loaded. `below`: at the end of the list.
 */
export function Inbox({ items, more = 0, below }: { items: InboxItem[]; more?: number; below?: ReactNode }) {
  // Never another one by itself: it would come under a pointer that was about to answer this one.
  const [first] = useState(() => (items.find((i) => !i.gone) ?? items[0])?.key);
  const [picked, setPicked] = useState<string>();
  const [seen, setSeen] = useState<string[]>([]);
  const list = useRef<HTMLDivElement>(null);
  const detail = useRef<HTMLDivElement>(null);
  const back = useRef("");
  const current = picked ?? first;
  const next = items.find((i) => i.key === current)?.gone ? items.find((i) => !i.gone) : undefined;

  // On a phone one takes the place of the other, and the focus goes with it.
  useLayoutEffect(() => {
    if (picked) {
      if (!list.current?.offsetParent) detail.current?.focus({ preventScroll: true });
    } else if (back.current) list.current?.querySelector<HTMLElement>(`[data-key="${back.current}"]`)?.focus();
    back.current = picked ?? "";
  }, [picked]);

  function open(key: string) {
    setSeen([...new Set([...seen, ...(current ? [current] : []), key])]);
    setPicked(key);
  }

  const waiting = items.filter((i) => !i.gone).length + more;
  return (
    <div className="lg:grid lg:rounded-xl lg:border lg:border-line lg:bg-surface lg:shadow-xs lg:min-h-[560px] lg:grid-cols-[320px_minmax(0,1fr)] lg:overflow-hidden">
      <div
        ref={list}
        className={`max-lg:overflow-hidden max-lg:rounded-xl max-lg:border max-lg:border-line max-lg:bg-surface lg:border-r lg:border-line ${picked ? "max-lg:hidden" : ""}`}
      >
        <ol aria-label="What waits">
          {items.map((item) => (
            <li key={item.key} className="border-b border-line max-lg:last:border-b-0">
              <button
                type="button"
                data-key={item.key}
                aria-current={item.key === current || undefined}
                onClick={() => open(item.key)}
                className="relative block w-full cursor-pointer px-4 py-3.5 text-left hover:bg-surface-2 focus-visible:-outline-offset-2 lg:aria-[current]:bg-surface-2 lg:aria-[current]:before:absolute lg:aria-[current]:before:inset-y-0 lg:aria-[current]:before:left-0 lg:aria-[current]:before:w-[3px] lg:aria-[current]:before:bg-primary"
              >
                <span className="mb-0.5 flex justify-between gap-2 text-xs text-muted">
                  {item.gone ? "No longer waits" : item.kind}
                  <time dateTime={item.at} title={formatDateTime(item.at)} className="tabular-nums">
                    {when(item.at)}
                  </time>
                </span>
                <span
                  className={`line-clamp-3 text-sm leading-snug break-words ${item.gone ? "text-muted" : "font-semibold"}`}
                >
                  {item.title}
                </span>
              </button>
            </li>
          ))}
        </ol>
        {below}
      </div>
      <div
        ref={detail}
        tabIndex={-1}
        className={`min-w-0 outline-none lg:px-7 lg:py-6 ${picked ? "" : "max-lg:hidden"}`}
      >
        <button
          type="button"
          className="btn btn-ghost btn-sm mb-3 -ml-2 lg:hidden"
          onClick={() => setPicked(undefined)}
        >
          ‹ {waiting ? `All ${waiting}` : "Back to the list"}
        </button>
        {items.map(
          (item) =>
            (item.key === current || seen.includes(item.key)) && (
              <div key={item.key} hidden={item.key !== current}>
                {item.pane}
              </div>
            ),
        )}
        {next && (
          <p className="mt-6 border-t border-line pt-4 text-right">
            <button
              type="button"
              className="btn btn-sm max-w-full"
              onClick={() => {
                open(next.key);
                detail.current?.focus(); // this button goes
              }}
            >
              <span className="truncate">Next: {next.title}</span>
            </button>
          </p>
        )}
      </div>
    </div>
  );
}

/** The time of today, and the day of any other. */
function when(at: string) {
  const day = dateIn(browserTimeZone(), new Date(at));
  return day === dateIn(browserTimeZone()) ? formatTime(at) : formatDay(day);
}
