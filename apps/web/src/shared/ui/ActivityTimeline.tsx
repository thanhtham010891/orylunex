import type { ReactNode } from "react";
import { describeError } from "../api/errors";
import { formatDateTime } from "../lib/format";
import { Icon, type IconName } from "./Icon";

/** What every history event has, whatever it is the history of. */
export interface TimelineEvent {
  id: number;
  type: string;
  created_at: string;
  via: string | null;
  /** Who made it: a person or an agent (null: the scheduler, or an assistant that did not name itself). */
  actor?: { name: string } | null;
}

/** Who made an event, in words; null when nothing is known of it. */
export function byWhom(event: TimelineEvent): string | null {
  if (event.actor) return event.actor.name;
  if (event.via === "scheduler") return "Orylunex";
  return event.via === "assistant" ? "an assistant" : null;
}

/** How one event reads: an icon, a line per change and, for a comment, its text. */
export interface DescribedEvent {
  icon: IconName;
  lines: ReactNode[];
  /** What the body is about, such as the question it answers; folded by itself. */
  above?: ReactNode;
  body?: ReactNode;
  /** What can be opened below the lines, with no box around it. Not shown in a `boxed` history. */
  more?: ReactNode;
}

/** A history loaded a page at a time; `total` is unknown when the server does not count it. */
export interface TimelinePages<E> {
  items: E[];
  total?: number;
  isLoading: boolean;
  error: unknown;
  hasMore: boolean;
  more: () => void;
  loadingMore: boolean;
}

const ROUND = "grid size-6 place-items-center rounded-full border border-line bg-surface text-muted";

/**
 * One entry as a box of its own: a tinted header says who, what and when, and what was written or changed is below, on
 * the plain surface. Its icon is centred on the left border of the card around it, which must have 16 px of padding and
 * not clip.
 */
export function EntryBox({
  icon,
  by,
  what,
  at,
  time,
  children,
}: {
  icon: IconName;
  by: string | null;
  /** After the name: what was done, or what it is about. */
  what?: ReactNode;
  at: string;
  /** `at`, as it is shown. */
  time: string;
  children: ReactNode;
}) {
  return (
    <div className="relative rounded-lg border border-line bg-surface">
      <span className={`absolute top-1 left-[-29.5px] ${ROUND}`}>
        <Icon name={icon} className="size-3" />
      </span>
      <div className="flex min-h-8 items-baseline gap-2 rounded-t-lg border-b border-line bg-primary-soft px-3 py-1.5 text-[13px] text-fg-2">
        <p className="flex min-w-0 flex-1 flex-wrap items-baseline gap-x-1.5 [overflow-wrap:anywhere]">
          {by && <span className="font-semibold text-fg">{by}</span>}
          {what}
        </p>
        <time dateTime={at} className="shrink-0 text-xs tabular-nums">
          {time}
        </time>
      </div>
      <div className="px-3 py-2">{children}</div>
    </div>
  );
}

/**
 * A history, newest first, loaded a page at a time: each event with its time and who made it.
 * `describe` says what each event was; the feature that owns the events knows that. `about` names what an event is
 * about, when the history is of more than one thing.
 */
export function ActivityTimeline<E extends TimelineEvent>({
  history,
  describe,
  about,
  empty = "No activity yet.",
  boxed = false,
}: {
  history: TimelinePages<E>;
  describe: (event: E) => DescribedEvent;
  about?: (event: E) => ReactNode;
  /** What an empty history says. */
  empty?: string;
  /** Each entry is a box of its own (EntryBox): for texts, such as comments. */
  boxed?: boolean;
}) {
  const { items: events, total, isLoading, error, hasMore, more, loadingMore } = history;
  return (
    <>
      {isLoading && <div className="skeleton h-16" />}
      {error && <p className="text-danger">Could not load activity. {describeError(error)}</p>}
      {!isLoading && !error && events.length === 0 && <p className="text-muted italic">{empty}</p>}

      {events.length > 0 && (
        <ol
          className={`relative grid grid-cols-[minmax(0,1fr)] gap-3.5 ${boxed ? "" : "before:absolute before:top-2 before:bottom-2 before:left-[11px] before:w-px before:bg-line"}`}
        >
          {events.map((event) => {
            const { icon, lines, above, body, more: opens } = describe(event);
            const by = byWhom(event);
            if (boxed)
              return (
                <li key={event.id} data-event-type={event.type}>
                  <EntryBox
                    icon={icon}
                    by={by}
                    what={lines.map((line, i) => (
                      <span key={i}>{line}</span>
                    ))}
                    at={event.created_at}
                    time={formatDateTime(event.created_at)}
                  >
                    {above}
                    {body}
                  </EntryBox>
                </li>
              );
            return (
              <li key={event.id} className="relative flex gap-3" data-event-type={event.type}>
                <span className={`z-[1] shrink-0 ${ROUND}`}>
                  <Icon name={icon} className="size-3" />
                </span>
                <div className="min-w-0 flex-1 pt-0.5">
                  {about && <p className="text-xs text-muted">{about(event)}</p>}
                  {lines.map((line, i) => (
                    <p key={i} className="text-[13px] break-words text-fg">
                      {line}
                    </p>
                  ))}
                  {body && (
                    <div className="my-1 rounded-md border border-line bg-surface-2/50 px-3 py-2">
                      {above}
                      {body}
                    </div>
                  )}
                  <time dateTime={event.created_at} className="text-xs text-muted">
                    {formatDateTime(event.created_at)}
                  </time>
                  {by && <span className="text-xs text-muted"> · by {by}</span>}
                  {opens}
                </div>
              </li>
            );
          })}
        </ol>
      )}

      {hasMore && (
        <button type="button" className="btn btn-ghost mt-3 w-full" disabled={loadingMore} onClick={more}>
          {loadingMore
            ? "Loading…"
            : total === undefined
              ? "Show older activity"
              : `Show older activity (${total - events.length} more)`}
        </button>
      )}
    </>
  );
}

/** Quotes a value in an event's line. */
export const Quoted = ({ children }: { children: ReactNode }) => <span className="font-semibold">“{children}”</span>;
