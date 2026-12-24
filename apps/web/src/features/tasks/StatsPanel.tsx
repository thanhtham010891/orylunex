import { Link } from "react-router";
import type { Stats } from "./types";

const CELL = "flex items-baseline gap-1.5 md:block md:px-4 md:py-3";
const LABEL = "text-xs font-medium text-muted";
const VALUE = "text-sm font-semibold tracking-tight tabular-nums md:mt-0.5 md:text-xl";

function Stat({
  label,
  value,
  title,
  className = "",
}: {
  label: string;
  value: number | undefined;
  title?: string;
  className?: string;
}) {
  return (
    <div className={`${CELL} ${className}`} title={title}>
      <div className={LABEL}>{label}</div>
      <div className={VALUE}>{value ?? "–"}</div>
    </div>
  );
}

/** The statistics of a scope's tasks: a row of cells, or on a phone one line with the numbers to act on. The overdue
 * number opens the list of those tasks, without the other filters (the search box then shows "is:overdue"): this list,
 * or the one at `overdueTo`. */
export function StatsPanel({ stats, overdueTo = "?overdue=true" }: { stats: Stats | undefined; overdueTo?: string }) {
  const percent = stats?.percent_done ?? 0;
  return (
    <section
      aria-label="Statistics"
      className="card mb-4 flex flex-wrap items-baseline gap-x-4 gap-y-1 divide-line px-4 py-2 md:mb-5 md:grid md:grid-cols-[repeat(4,minmax(0,1fr))_minmax(0,1.6fr)] md:items-stretch md:gap-0 md:divide-x md:p-0"
    >
      <Stat label="Total" value={stats?.total} className="max-md:hidden" />
      <Stat
        label="Open"
        value={stats && stats.open + stats.in_progress + stats.pending}
        title={stats ? `${stats.open} open, ${stats.in_progress} in progress, ${stats.pending} pending` : undefined}
      />
      <Stat label="Completed" value={stats?.done} className="max-md:hidden" />
      {stats?.overdue ? (
        <Link
          to={overdueTo}
          replace={overdueTo.startsWith("?")}
          title="Show the overdue tasks"
          className={`${CELL} group hover:bg-surface-2 focus-visible:-outline-offset-2`}
        >
          <div className={LABEL}>Overdue</div>
          <div className={`${VALUE} text-danger group-hover:underline`}>{stats.overdue}</div>
        </Link>
      ) : (
        <Stat label="Overdue" value={stats?.overdue} />
      )}
      <div className="flex items-baseline gap-1.5 md:flex-col md:items-stretch md:justify-center md:gap-2 md:px-4 md:py-3">
        <div className="flex items-baseline gap-1.5 md:justify-between">
          <span className={LABEL}>Progress</span>
          <span className="text-sm font-semibold tabular-nums">{percent}%</span>
        </div>
        <div
          role="progressbar"
          aria-label="Completion"
          aria-valuemin={0}
          aria-valuemax={100}
          aria-valuenow={percent}
          className="h-1.5 overflow-hidden rounded-full bg-surface-3 max-md:hidden"
        >
          <div
            className="h-full rounded-full bg-primary transition-[width] duration-500"
            style={{ width: `${percent}%` }}
          />
        </div>
      </div>
    </section>
  );
}
