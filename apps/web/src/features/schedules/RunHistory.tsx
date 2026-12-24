import { useMemo, useState } from "react";
import { Link } from "react-router";
import { formatDateTime, parseDay } from "../../shared/lib/format";
import { knownTimeZone } from "../../shared/lib/orgDate";
import { Section } from "../../shared/ui/Feedback";
import { STATUS_LABEL, StatusChip, type TaskStatus } from "../tasks";
import { useScheduleRuns } from "./api";
import { nextRunLabel } from "./describe";
import type { Rule, RunRef } from "./types";
import { describeError } from "../../shared/api/errors";

const PAGE = 10;
/** From this many runs on, a strip of colored squares gives the overview above the list. */
const STRIP_FROM = 10;

/** Squares of the overview strip. An open run has a dashed border, so it does not look like a checkbox. */
const TONE: Record<TaskStatus, string> = {
  open: "border-dashed border-primary bg-primary-soft",
  in_progress: "border-dashed border-info bg-info-soft",
  pending: "border-dashed border-warning bg-warning-soft", // never for a run; here for completeness
  done: "border-success bg-success",
  missed: "border-danger bg-danger",
  skipped: "border-line bg-surface-3",
};

type DueLabel = (run: RunRef) => string;

/** When a run is due: its date and time in the time zone they were set in, or its date for a date-only run. One
 * formatter for each zone serves every run (creating one per run is slow on a long history). */
function dueLabeler(): DueLabel {
  const day = { weekday: "short", month: "short", day: "numeric", year: "numeric" } as const;
  const zones = new Map<string | null, Intl.DateTimeFormat>();
  const timedIn = (zone: string | null) => {
    let timed = zones.get(zone);
    if (!timed) {
      timed = new Intl.DateTimeFormat(undefined, {
        ...day,
        timeZone: knownTimeZone(zone),
        hour: "2-digit",
        minute: "2-digit",
      });
      zones.set(zone, timed);
    }
    return timed;
  };
  const dated = new Intl.DateTimeFormat(undefined, day);
  return (run) => (run.due_at ? timedIn(run.timezone).format(new Date(run.due_at)) : dated.format(parseDay(run.due)));
}

function Strip({ runs, dueLabel }: { runs: RunRef[]; dueLabel: DueLabel }) {
  return (
    <div className="border-b border-line px-4 py-3">
      <ol aria-label="Overview of the runs, oldest first" className="flex flex-wrap gap-1">
        {runs.map((run) => (
          <li key={run.id}>
            <Link
              to={`/tasks/${run.id}`}
              title={`#${run.run_no} · ${dueLabel(run)} · ${STATUS_LABEL[run.status]}`}
              aria-label={`Run #${run.run_no}, due ${dueLabel(run)}: ${STATUS_LABEL[run.status]}`}
              className={`block size-4 rounded-sm border-[1.5px] hover:ring-2 hover:ring-primary/40 ${TONE[run.status]}`}
            />
          </li>
        ))}
      </ol>
      <p className="mt-2 flex flex-wrap gap-3 text-xs text-muted" aria-hidden="true">
        {/* Object.keys of a Record keyed by a union gives exactly that union. */}
        {(Object.keys(TONE) as TaskStatus[]).map((status) => (
          <span key={status} className="flex items-center gap-1.5">
            <span className={`inline-block size-3 rounded-sm border-[1.5px] ${TONE[status]}`} />
            {STATUS_LABEL[status]}
          </span>
        ))}
      </p>
    </div>
  );
}

/** The runs of a schedule, newest first, PAGE at a time (loaded from the server a page of its own at a time); each row
 * opens the run. Past STRIP_FROM runs, a strip of squares colored by status shows the loaded ones at a glance. */
export function RunHistory({
  schedule,
}: {
  schedule: { id: number; rule: Rule; next_run_at: string | null; next_due: string | null };
}) {
  const { items: runs, total, isLoading, error, hasMore, more, loadingMore } = useScheduleRuns(schedule.id);
  const [shown, setShown] = useState(PAGE);
  const [dueLabel] = useState(dueLabeler);
  // The strip can hold many squares: built again only when the loaded runs change.
  const strip = useMemo(
    () => (runs.length >= STRIP_FROM ? <Strip runs={[...runs].reverse()} dueLabel={dueLabel} /> : null),
    [runs, dueLabel],
  );
  const next = nextRunLabel(schedule);
  const showMore = () => {
    if (shown + PAGE >= runs.length && hasMore) more(); // the next page comes while the last loaded ones are shown
    setShown((n) => n + PAGE);
  };
  const left = Math.max(total, runs.length) - shown;

  return (
    <Section id="runs-heading" icon="calendar" title="Runs" count={total || undefined} bodyClassName="">
      {isLoading && <div className="skeleton m-4 h-10" />}
      {error && <p className="px-4 py-3.5 text-danger">Could not load the runs. {describeError(error)}</p>}
      {!isLoading && !error && runs.length === 0 && (
        <p className="px-4 py-3.5 text-[13px] text-muted">No runs yet.{next && ` The first one is due ${next}.`}</p>
      )}
      {strip}
      {runs.length > 0 && (
        <ol aria-label="Runs, newest first" className="divide-y divide-line">
          {runs.slice(0, shown).map((run) => (
            <li key={run.id}>
              <Link
                to={`/tasks/${run.id}`}
                className="flex flex-wrap items-center gap-x-3 gap-y-1 px-4 py-2.5 text-[13px] hover:bg-surface-2"
              >
                <span className="w-10 font-medium text-muted tabular-nums">#{run.run_no}</span>
                <span className="text-fg">{dueLabel(run)}</span>
                <span className="ml-auto flex items-center gap-3">
                  {run.completed_at && <span className="text-xs text-muted">{formatDateTime(run.completed_at)}</span>}
                  <StatusChip status={run.status} />
                </span>
              </Link>
            </li>
          ))}
        </ol>
      )}
      {left > 0 && (
        <div className="border-t border-line px-4 py-2">
          <button type="button" className="btn-ghost text-[13px]" disabled={loadingMore} onClick={showMore}>
            Show {Math.min(PAGE, left)} more
          </button>
        </div>
      )}
    </Section>
  );
}
