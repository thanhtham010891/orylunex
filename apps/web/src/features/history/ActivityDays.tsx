import { useEffect, useRef } from "react";
import { Link } from "react-router";
import { describeError } from "../../shared/api/errors";
import { formatTime } from "../../shared/lib/format";
import { browserTimeZone, dateIn } from "../../shared/lib/orgDate";
import { byWhom, type DescribedEvent, EntryBox, type TimelinePages } from "../../shared/ui/ActivityTimeline";
import { Collapsible } from "../../shared/ui/Collapsible";
import { dayHeading, feedDays, type FeedRun } from "./feedDays";
import { taskAnchor, type ActivityEvent } from "./types";

/**
 * The activity of every task, newest first, by day: each run of events on one task by one actor under its task, one
 * line per event (identical events in a row once, counted). A comment, a question or an answer stands on its own, the
 * start of its text below its line. Older events load as the
 * end of the list comes into view, or with the button.
 */
export function ActivityDays({
  history,
  describe,
  empty = "No activity yet.",
}: {
  history: TimelinePages<ActivityEvent>;
  describe: (event: ActivityEvent) => DescribedEvent;
  empty?: string;
}) {
  const { items, isLoading, error, hasMore, more, loadingMore } = history;
  const end = useRef<HTMLDivElement>(null);
  // How many events were shown when older ones were last asked for by scrolling: once each, so a page that fails to
  // load is not asked for again and again while the end stays in view (the button still asks).
  const askedAt = useRef(-1);
  const shown = items.length;
  useEffect(() => {
    const target = end.current;
    if (!target || !hasMore || loadingMore || typeof IntersectionObserver === "undefined") return;
    const seen = new IntersectionObserver((entries) => {
      if (!entries.some((e) => e.isIntersecting) || askedAt.current === shown) return;
      askedAt.current = shown;
      more();
    });
    seen.observe(target);
    return () => seen.disconnect();
  }, [hasMore, loadingMore, more, shown]);

  const today = dateIn(browserTimeZone());
  return (
    <>
      {isLoading && <div className="skeleton h-16" />}
      {error && <p className="text-danger">Could not load activity. {describeError(error)}</p>}
      {!isLoading && !error && items.length === 0 && <p className="text-muted italic">{empty}</p>}

      {feedDays(items).map(({ day, runs }) => (
        <section key={day} aria-labelledby={`day-${day}`} className="mb-4 last:mb-0">
          <h3 id={`day-${day}`} className="text-xs font-semibold tracking-wide text-muted uppercase">
            {dayHeading(day, today)}
          </h3>
          <ol className="mt-3 grid grid-cols-[minmax(0,1fr)] gap-3">
            {runs.map((run) => (
              <Run key={run.key} run={run} describe={describe} />
            ))}
          </ol>
        </section>
      ))}

      {hasMore && (
        <div ref={end}>
          <button type="button" className="btn btn-ghost mt-3 w-full" disabled={loadingMore} onClick={more}>
            {loadingMore ? "Loading…" : "Show older activity"}
          </button>
        </div>
      )}
    </>
  );
}

/** What the header of a text says between who wrote it and the task; the text says the rest. */
const WROTE: Partial<Record<ActivityEvent["type"], string>> = {
  commented: "commented on",
  asked: "asked about",
  answered: "answered on",
};

function Run({ run, describe }: { run: FeedRun; describe: (event: ActivityEvent) => DescribedEvent }) {
  const first = run.events[0]?.event;
  if (!first) return null;
  const wrote = WROTE[first.type];
  return (
    <li>
      <EntryBox
        icon={describe(first).icon}
        by={byWhom(first)}
        what={
          <>
            {wrote && <span>{wrote}</span>}
            <Link
              to={`/tasks/${run.task.id}#${taskAnchor(first.type)}`}
              className="max-w-full min-w-0 truncate font-medium text-fg hover:text-primary"
            >
              <span className="text-fg-2">#{run.task.id}</span> {run.task.title}
            </Link>
          </>
        }
        at={first.created_at}
        time={formatTime(first.created_at)}
      >
        <ul className="grid grid-cols-[minmax(0,1fr)] gap-0.5">
          {run.events.map(({ event, times }, index) => {
            const { lines, above, body } = describe(event);
            return (
              <li key={event.id} data-event-type={event.type}>
                {!wrote && (
                  <div className="flex items-baseline gap-2 text-[13px] text-fg">
                    <p className="min-w-0 flex-1 [overflow-wrap:anywhere]">
                      {lines.map((line, i) => (
                        <span key={i}>
                          {i > 0 && " · "}
                          {line}
                        </span>
                      ))}
                      {times > 1 && <span className="ml-1 text-xs text-muted">×{times}</span>}
                    </p>
                    {/* The time of the newest is in the header. */}
                    {index > 0 && (
                      <time dateTime={event.created_at} className="shrink-0 text-xs text-muted tabular-nums">
                        {formatTime(event.created_at)}
                      </time>
                    )}
                  </div>
                )}
                {body && (
                  <div className={`md-quiet ${wrote ? "" : "mt-1"}`}>
                    {above}
                    <Collapsible compact>{body}</Collapsible>
                  </div>
                )}
              </li>
            );
          })}
        </ul>
      </EntryBox>
    </li>
  );
}
