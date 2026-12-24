import { Link } from "react-router";
import { plural } from "../../shared/lib/format";
import { Icon } from "../../shared/ui/Icon";
import { isDone, isMilestone } from "../tasks";
import { type Arrow, arrowEnd, ROW, countsWorkingDays, type Critical } from "./chartParts";
import type { Timeline, TimelineTask } from "./types";
import type { RowRange } from "./useVisibleRows";

/** The chart's first column: each task's name, and whether it is critical or how much it can slip. Only `rows` are
 * drawn; each says its place in the whole list. The two ends of the `picked` arrow are marked From and To. */
export function TimelineNames({
  data,
  critical,
  rows,
  picked,
  onToday,
}: {
  data: Timeline;
  critical: (t: TimelineTask) => Critical;
  rows: RowRange;
  picked: Arrow | null;
  /** Brings today into view; null when the calendar does not reach today. */
  onToday: (() => void) | null;
}) {
  return (
    <div className="w-36 shrink-0 border-r border-line md:w-65">
      <div className="flex h-14 items-end justify-between border-b border-line px-2 pb-2 text-xs font-medium text-muted md:px-4">
        Task
        {onToday && (
          <button type="button" className="btn btn-sm -mb-1" onClick={onToday}>
            Today
          </button>
        )}
      </div>
      <ul aria-label="Scheduled tasks" style={{ height: data.tasks.length * ROW, paddingTop: rows.from * ROW }}>
        {data.tasks.slice(rows.from, rows.to).map((t, i) => {
          const end = arrowEnd(picked, t.id);
          return (
            <li
              key={t.id}
              aria-setsize={data.tasks.length}
              aria-posinset={rows.from + i + 1}
              className={`flex items-center gap-2 border-b border-line/60 px-2 md:px-4 ${end ? "bg-primary-soft" : ""}`}
              style={{ height: ROW }}
            >
              <Icon
                name={isMilestone(t) ? "diamond" : isDone(t) ? "checkCircle" : "circle"}
                className={`size-3.5 shrink-0 ${isDone(t) ? "text-success" : critical(t) === "chain" ? "text-danger" : isMilestone(t) ? "text-primary" : "text-muted"}`}
              />
              <Link
                to={`/tasks/${t.id}`}
                className={`min-w-0 flex-1 truncate text-[13px] hover:text-primary ${isDone(t) ? "text-muted line-through" : ""}`}
              >
                {t.title}
              </Link>
              {end && (
                <span className="rounded bg-fg px-1.5 text-[11px] font-semibold text-surface">
                  {end === "from" ? "From" : "To"}
                </span>
              )}
              {t.slip_days !== null && t.slip_days > 0 && !isDone(t) && (
                <span
                  className="text-[11px] font-semibold text-warning max-md:hidden"
                  title={`Due ${plural(t.slip_days, countsWorkingDays(data) ? "working day" : "day")} later than in the baseline`}
                >
                  +{t.slip_days}d
                </span>
              )}
              {critical(t) === "chain" ? (
                <span className="text-[11px] font-semibold text-danger max-md:hidden">Critical</span>
              ) : critical(t) === "longest" ? (
                <span
                  className="text-[11px] text-danger max-md:hidden"
                  title="No task is linked to this one. It is on the critical path only because it is the longest: the work cannot end in fewer days."
                >
                  Longest
                </span>
              ) : (
                t.slack_days !== null &&
                t.slack_days > 0 && (
                  <span
                    className="text-[11px] text-muted max-md:hidden"
                    title={`Can slip ${plural(t.slack_days, countsWorkingDays(data) ? "working day" : "day")} without delaying the end`}
                  >
                    {t.slack_days}d slack
                  </span>
                )
              )}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
