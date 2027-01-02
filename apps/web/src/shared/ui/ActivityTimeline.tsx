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

/** How one event reads: an icon and a line per change. */
export interface DescribedEvent {
  icon: IconName;
  lines: ReactNode[];
  /** What can be opened below the lines. */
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
 * A history, newest first, loaded a page at a time: each event with its time and who made it.
 * `describe` says what each event was; the feature that owns the events knows that. `about` names what an event is
 * about, when the history is of more than one thing.
 */
export function ActivityTimeline<E extends TimelineEvent>({
  history,
  describe,
  about,
  empty = "No activity yet.",
}: {
  history: TimelinePages<E>;
  describe: (event: E) => DescribedEvent;
  about?: (event: E) => ReactNode;
  /** What an empty history says. */
  empty?: string;
}) {
  const { items: events, total, isLoading, error, hasMore, more, loadingMore } = history;
  return (
    <>
      {isLoading && <div className="skeleton h-16" />}
      {error && <p className="text-danger">Could not load activity. {describeError(error)}</p>}
      {!isLoading && !error && events.length === 0 && <p className="text-muted italic">{empty}</p>}

      {events.length > 0 && (
        <ol className="relative grid grid-cols-[minmax(0,1fr)] gap-3.5 before:absolute before:top-2 before:bottom-2 before:left-[11px] before:w-px before:bg-line">
          {events.map((event) => {
            const { icon, lines, more: opens } = describe(event);
            const by = byWhom(event);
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
