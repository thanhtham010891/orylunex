import { type ReactNode, useId, useLayoutEffect, useRef, useState } from "react";
import { formatDateTime, formatDay, formatTime } from "../lib/format";
import { browserTimeZone, dateIn } from "../lib/orgDate";
import { Icon, type IconName } from "./Icon";

/** One thing that waits for an answer. */
export interface InboxItem {
  key: string;
  /** What it is, in a word. */
  kind: string;
  icon: IconName;
  /** Something is wrong, more than a question. */
  alarm?: boolean;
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
 * What waits, one card under the other. Each opens and closes in its place, the first is open. One that was opened stays
 * as it was left, with what was written in it. `below`: at the end.
 */
export function Inbox({ items, below }: { items: InboxItem[]; below?: ReactNode }) {
  // None opens or closes by itself: it would move what is under a pointer that was about to answer.
  const [open, setOpen] = useState(() => [(items.find((i) => !i.gone) ?? items[0])?.key]);
  const [seen, setSeen] = useState(open);
  const cards = useRef<HTMLOListElement>(null);
  const id = useId();

  // One opened low on the screen goes to its top: what it shows is still being read, and needs the room.
  const last = open.at(-1);
  const before = useRef(open);
  useLayoutEffect(() => {
    const card = cards.current?.querySelector(`[data-key="${last}"]`);
    if (last && !before.current.includes(last) && card && card.getBoundingClientRect().top > window.innerHeight / 2)
      card.scrollIntoView({ block: "start" });
    before.current = open;
  }, [open, last]);

  function toggle(key: string) {
    setOpen(open.includes(key) ? open.filter((k) => k !== key) : [...open, key]);
    if (!seen.includes(key)) setSeen([...seen, key]);
  }

  return (
    <div>
      <ol ref={cards} aria-label="What waits" className="grid grid-cols-[minmax(0,1fr)] gap-3">
        {items.map((item) => {
          const shown = open.includes(item.key);
          const pane = `${id}-${item.key}`;
          return (
            <li key={item.key} data-key={item.key} className="card scroll-mt-4 overflow-clip max-lg:scroll-mt-16">
              <button
                type="button"
                aria-expanded={shown}
                aria-controls={seen.includes(item.key) ? pane : undefined}
                onClick={() => toggle(item.key)}
                className={`flex w-full cursor-pointer items-center gap-3 px-4 py-3 text-left hover:bg-surface-2 focus-visible:-outline-offset-2 lg:px-7 ${shown ? "bg-surface-2" : ""}`}
              >
                <span
                  className={`grid size-8 shrink-0 place-items-center rounded-lg ${item.gone ? "bg-surface-3 text-muted" : item.alarm ? "bg-warning-soft text-warning" : "bg-primary-soft text-primary"}`}
                >
                  <Icon name={item.gone ? "check" : item.icon} className="size-4" />
                </span>
                <span className="min-w-0 flex-1">
                  <span className={shown ? "text-[15px] font-semibold" : "text-xs text-muted"}>
                    {item.gone ? "No longer waits" : item.kind}
                  </span>
                  {/* Open, its title and since when it waits are right below. */}
                  <span
                    className={
                      shown
                        ? "sr-only"
                        : `line-clamp-2 text-sm leading-snug break-words ${item.gone ? "text-muted" : "font-medium"}`
                    }
                  >
                    {item.title}
                  </span>
                </span>
                {!shown && (
                  <time
                    dateTime={item.at}
                    title={formatDateTime(item.at)}
                    className="shrink-0 text-xs text-muted tabular-nums"
                  >
                    {when(item.at)}
                  </time>
                )}
                <Icon
                  name="chevronRight"
                  className={`size-4 shrink-0 text-muted transition-transform ${shown ? "rotate-90" : ""}`}
                />
              </button>
              {seen.includes(item.key) && (
                <div id={pane} hidden={!shown} className="border-t border-line">
                  {item.pane}
                </div>
              )}
            </li>
          );
        })}
      </ol>
      {below}
    </div>
  );
}

/** The time of today, and the day of any other. */
function when(at: string) {
  const day = dateIn(browserTimeZone(), new Date(at));
  return day === dateIn(browserTimeZone()) ? formatTime(at) : formatDay(day);
}
