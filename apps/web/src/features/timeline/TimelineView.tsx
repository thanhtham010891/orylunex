import { useState } from "react";
import { useSearchParams } from "react-router";
import { Link } from "react-router";
import { dayNumber, fromDayNumber } from "../../shared/lib/dates";
import { formatDay, plural } from "../../shared/lib/format";
import { orgTodayIso } from "../../shared/lib/orgDate";
import { blockingError } from "../../shared/api/refresh";
import { EmptyState, QueryError, SkeletonList } from "../../shared/ui/Feedback";
import { Icon } from "../../shared/ui/Icon";
import { BaselineBar } from "./BaselineBar";
import { countsWorkingDays, type Zoom, ZOOMS } from "./chartParts";
import { TimelineChart } from "./TimelineChart";
import { useTimeline } from "./api";
import type { Timeline } from "./types";
import { formatDayTime, isDone, isOpen } from "../tasks";

function Summary({ data }: { data: Timeline }) {
  const open = data.tasks.filter((t) => isOpen(t)).length;
  return (
    <section
      aria-label="Timeline summary"
      className="card mb-4 grid grid-cols-2 divide-line md:grid-cols-4 md:divide-x"
    >
      {[
        ["Scheduled", data.tasks.length],
        ["Open", open],
        ["Critical path", plural(data.critical_path_days, countsWorkingDays(data) ? "working day" : "day")],
        ["Date conflicts", data.warnings.length],
      ].map(([label, value]) => (
        <div key={label} className="px-4 py-3">
          <div className="text-xs font-medium text-muted">{label}</div>
          <div
            className={`mt-0.5 text-lg font-semibold tabular-nums ${label === "Date conflicts" && data.warnings.length ? "text-warning" : ""}`}
          >
            {value}
          </div>
        </div>
      ))}
    </section>
  );
}

/** Date conflicts shown before "Show all": a long list would push the chart off the screen. */
const FIRST_CONFLICTS = 5;

function Warnings({ data }: { data: Timeline }) {
  const [all, setAll] = useState(false);
  if (!data.warnings.length) return null;
  return (
    <section
      aria-label="Date conflicts"
      className="mb-4 rounded-xl border border-warning/30 bg-warning-soft px-4 py-3 text-[13px]"
    >
      <h2 className="mb-1.5 flex items-center gap-2 font-semibold text-warning">
        <Icon name="alert" className="size-4" />
        {plural(data.warnings.length, "date conflict")}
      </h2>
      <ul className="flex flex-col gap-1 text-fg-2">
        {(all ? data.warnings : data.warnings.slice(0, FIRST_CONFLICTS)).map((w) => (
          <li key={`${w.task.id}-${w.blocker.id}`}>
            <Link to={`/tasks/${w.task.id}`} className="font-medium text-fg hover:text-primary">
              {w.task.title}
            </Link>{" "}
            starts {formatDayTime(w.starts, w.starts_time)} but waits for{" "}
            <Link to={`/tasks/${w.blocker.id}`} className="font-medium text-fg hover:text-primary">
              {w.blocker.title}
            </Link>
            , due {formatDayTime(w.blocker_due, w.blocker_due_time)}.
          </li>
        ))}
      </ul>
      {data.warnings.length > FIRST_CONFLICTS && (
        <button type="button" className="btn btn-sm mt-2.5" aria-expanded={all} onClick={() => setAll(!all)}>
          {all ? "Show fewer" : `Show all ${data.warnings.length}`}
        </button>
      )}
    </section>
  );
}

/** Tasks without a due date shown before "Show all": with 3,000 of them on a slow machine, the tab opens in 1.2 s, not 2.1 s. */
const FIRST_UNSCHEDULED = 50;

function Unscheduled({ tasks }: { tasks: Timeline["unscheduled"] }) {
  const [all, setAll] = useState(false);
  if (!tasks.length) return null;
  return (
    <section aria-labelledby="unscheduled-heading" className="mt-6">
      <h2 id="unscheduled-heading" className="eyebrow mb-2">
        Without due date ({tasks.length})
      </h2>
      <ul className="flex flex-wrap gap-1.5">
        {(all ? tasks : tasks.slice(0, FIRST_UNSCHEDULED)).map((t) => (
          <li key={t.id}>
            <Link to={`/tasks/${t.id}`} className={`chip hover:bg-surface-2 ${isDone(t) ? "line-through" : ""}`}>
              {t.title}
            </Link>
          </li>
        ))}
      </ul>
      {tasks.length > FIRST_UNSCHEDULED && (
        <button type="button" className="btn btn-sm mt-2.5" aria-expanded={all} onClick={() => setAll(!all)}>
          {all ? "Show fewer" : `Show all ${tasks.length}`}
        </button>
      )}
    </section>
  );
}

/**
 * The timelines of all tasks and of Home show the finished tasks of these last days only, older ones on request: years
 * of finished work would make them slow to load and draw. Unfinished tasks are all shown.
 */
export const FINISHED_DAYS = 90;

/** A longer timeline opens at months: one far date, maybe a typo, would have every day up to it drawn. */
const LONG_DAYS = 5 * 366;

/** Days, weeks or months: how wide a day is drawn. Kept in the URL (`zoom`), days by default. */
function ZoomSwitch({ zoom, onZoom }: { zoom: Zoom; onZoom: (zoom: Zoom) => void }) {
  return (
    <div role="group" aria-label="Zoom" className="inline-flex rounded-lg border border-line bg-surface-2 p-0.5">
      {/* Object.keys of ZOOMS are the Zoom names. */}
      {(Object.keys(ZOOMS) as Zoom[]).map((z) => (
        <button
          key={z}
          type="button"
          aria-pressed={zoom === z}
          onClick={() => onZoom(z)}
          className="h-7 rounded-md px-2.5 text-xs font-medium text-fg-2 hover:text-fg aria-pressed:bg-surface aria-pressed:text-fg aria-pressed:shadow-xs"
        >
          {ZOOMS[z].label}
        </button>
      ))}
    </div>
  );
}

/** Gantt-style view of the scheduled tasks of a scope (all, Home or a project). */
export function TimelineView({ project }: { project?: number | "none" }) {
  const [older, setOlder] = useState(false);
  const windowed = typeof project !== "number";
  const since = fromDayNumber(dayNumber(orgTodayIso()) - FINISHED_DAYS);
  const doneSince = windowed && !older ? since : undefined;
  const { data, isLoading, error } = useTimeline(project, doneSince);
  const [params, setParams] = useSearchParams();
  const range = data?.range;
  const usual: Zoom = range && dayNumber(range.end) - dayNumber(range.start) > LONG_DAYS ? "month" : "day";
  const zoomParam = params.get("zoom");
  const zoom = (Object.keys(ZOOMS) as Zoom[]).find((z) => z === zoomParam) ?? usual;
  const setZoom = (next: Zoom) =>
    setParams(
      (prev) => {
        const out = new URLSearchParams(prev);
        if (next === usual) out.delete("zoom");
        else out.set("zoom", next);
        return out;
      },
      { replace: true },
    );
  if (isLoading) return <SkeletonList count={4} />;
  if (blockingError(error, data) || !data) return <QueryError error={error} what="Timeline" />;

  return (
    <>
      <Summary data={data} />
      {typeof project === "number" && <BaselineBar projectId={project} data={data} />}
      <Warnings data={data} />
      {data.range ? (
        <>
          <div className="mb-2 flex justify-end">
            <ZoomSwitch zoom={zoom} onZoom={setZoom} />
          </div>
          {/* Drawn again for another zoom, so it opens at today again. */}
          <TimelineChart key={zoom} data={data} range={data.range} zoom={zoom} />
        </>
      ) : (
        <EmptyState
          icon="timeline"
          title="Nothing scheduled yet"
          message="Give tasks a due date, and optionally a start date, to see them on the timeline."
        />
      )}
      <div className="mt-3 flex flex-wrap items-center gap-4 text-xs text-muted">
        <span className="flex items-center gap-1.5">
          <span className="size-2.5 rounded-sm bg-primary" /> Scheduled
        </span>
        <span className="flex items-center gap-1.5">
          <span className="size-2.5 rounded-sm bg-danger" /> Critical path
        </span>
        <span
          className="flex items-center gap-1.5"
          title="Critical only because it is the longest task: nothing is linked to it"
        >
          <span className="size-2.5 rounded-sm border border-danger bg-primary" /> Longest task, no dependencies
        </span>
        <span className="flex items-center gap-1.5" title="Waiting or on hold: still unfinished, still on the plan">
          <span className="size-2.5 rounded-sm bg-primary bg-[repeating-linear-gradient(135deg,rgb(0_0_0/0.3)_0_2px,transparent_2px_4px)]" />{" "}
          Pending
        </span>
        <span className="flex items-center gap-1.5">
          <span className="size-2.5 rounded-sm border border-success/30 bg-success-soft" /> Done
        </span>
        <span className="flex items-center gap-1.5">
          <span className="h-3 w-0.5 bg-primary/70" /> Today
        </span>
        {data.baseline && (
          <span className="flex items-center gap-1.5" title="Where the task was when the baseline was saved">
            <span className="h-1 w-3 rounded-full bg-muted/60" /> Baseline
          </span>
        )}
        {windowed && (
          <button type="button" className="btn btn-sm ml-auto" onClick={() => setOlder(!older)}>
            {older ? "Hide" : "Show"} tasks finished before {formatDay(since)}
          </button>
        )}
      </div>
      <Unscheduled tasks={data.unscheduled} />
    </>
  );
}
