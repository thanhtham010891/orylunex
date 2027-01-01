import { useEffect, useRef } from "react";
import { Link } from "react-router";
import { describeError } from "../../shared/api/errors";
import { formatTime } from "../../shared/lib/format";
import { browserTimeZone, dateIn } from "../../shared/lib/orgDate";
import { byWhom, type TimelinePages } from "../../shared/ui/ActivityTimeline";
import { Collapsible } from "../../shared/ui/Collapsible";
import type { Told } from "./describe";
import { dayHeading, feedDays, type FeedGroup, type RepeatedEvent } from "./feedDays";
import { taskAnchor, type ActivityEvent } from "./types";

/**
 * The activity of every task, newest first, by day, and in a day by task: who did what, and the start of what they wrote.
 * Older events load as the end of the list comes into view, or with the button.
 */
export function ActivityDays({
  history,
  describe,
  empty = "No activity yet.",
}: {
  history: TimelinePages<ActivityEvent>;
  describe: (event: ActivityEvent) => Told;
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

      {feedDays(items).map(({ day, groups }) => (
        <section key={day} aria-labelledby={`day-${day}`} className="mb-7 last:mb-0">
          <h3 id={`day-${day}`} className="mb-1.5 text-[13px] font-semibold text-muted">
            {dayHeading(day, today)}
          </h3>
          <ol className="grid grid-cols-[minmax(0,1fr)]">
            {groups.map((group) => (
              <Group key={group.task.id} group={group} describe={describe} />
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

/** What happened to a task that day: its last events, and the others once they are asked for. */
function Group({ group, describe }: { group: FeedGroup; describe: (event: ActivityEvent) => Told }) {
  const { task, shown, rest } = group;
  const first = (shown[0] ?? rest[0])?.event;
  const [newest, oldest] = [rest[0]?.event, rest.at(-1)?.event];
  if (!first) return null;
  return (
    <li className="grid grid-cols-[4rem_minmax(0,1fr)] gap-x-3.5 border-t border-line py-3.5 max-sm:gap-x-2">
      <time dateTime={first.created_at} className="pt-0.5 text-[13px] whitespace-nowrap text-muted tabular-nums">
        {formatTime(first.created_at)}
      </time>
      <div className="min-w-0">
        <h4 className="text-[15px] font-semibold break-words">
          <Link to={`/tasks/${task.id}#${taskAnchor(first.type)}`} className="hover:text-primary">
            <span className="mr-1 text-[13px] font-normal text-muted">#{task.id}</span> {task.title}
          </Link>
        </h4>
        <Events of={shown} describe={describe} />
        {newest && oldest && (
          <details className="mt-1 text-[13px]">
            <summary className="w-fit cursor-pointer text-muted hover:text-fg">
              {rest.length} more, {formatTime(oldest.created_at)}
              {oldest !== newest && ` to ${formatTime(newest.created_at)}`}
            </summary>
            <Events of={rest} describe={describe} timed />
          </details>
        )}
      </div>
    </li>
  );
}

function Events({
  of,
  describe,
  timed = false,
}: {
  of: RepeatedEvent[];
  describe: (event: ActivityEvent) => Told;
  timed?: boolean;
}) {
  return (
    <ul className="mt-1 grid grid-cols-[minmax(0,1fr)] gap-1 text-sm text-fg-2">
      {of.map(({ event, times }) => {
        const { lines, above, body } = describe(event);
        return (
          <li key={event.id} data-event-type={event.type}>
            <p className="[overflow-wrap:anywhere]">
              <b className="font-semibold text-fg">{byWhom(event) ?? "Somebody"}</b>{" "}
              {lines.map((line, i) => (
                <span key={i}>
                  {i > 0 && ", "}
                  {line}
                </span>
              ))}
              {times > 1 && <span className="ml-1 text-xs text-muted">×{times}</span>}
              {timed && (
                <time dateTime={event.created_at} className="ml-2 text-xs text-muted tabular-nums">
                  {formatTime(event.created_at)}
                </time>
              )}
            </p>
            {above && (
              <div className="md-quiet my-1 border-l-2 border-line-strong pl-3">
                <Collapsible lines={2}>{above}</Collapsible>
              </div>
            )}
            {body && (
              <div className="md-quiet mt-0.5">
                <Collapsible lines={2}>{body}</Collapsible>
              </div>
            )}
          </li>
        );
      })}
    </ul>
  );
}
