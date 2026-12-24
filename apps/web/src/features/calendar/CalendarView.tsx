import { useState } from "react";
import { useSearchParams } from "react-router";
import { dayNumber, fromDayNumber } from "../../shared/lib/dates";
import { formatDay } from "../../shared/lib/format";
import { orgTodayIso, orgWeekStart, orgWorkingDays } from "../../shared/lib/orgDate";
import { useMediaQuery } from "../../shared/lib/useMediaQuery";
import { blockingError } from "../../shared/api/refresh";
import { QueryError, SkeletonList } from "../../shared/ui/Feedback";
import { Icon } from "../../shared/ui/Icon";
import { useActionToast } from "../../shared/ui/Toast";
import type { DueMove, Task } from "../tasks";
import { MAX_SHOWN, useCalendarTasks, useMoveDue } from "./api";
import { CalendarAgenda } from "./CalendarAgenda";
import { CalendarDayCell } from "./CalendarDayCell";
import { addMonths, holidaysBetween, monthGrid, parseMonth } from "./month";

const WEEKDAY_NAMES = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];

/** Below Tailwind's `sm`, seven columns do not fit: the month is a list of days instead. */
export const NARROW = "(max-width: 639px)";

const monthName = (month: string) =>
  new Date(`${month}-01T00:00:00Z`).toLocaleString(undefined, { month: "long", year: "numeric", timeZone: "UTC" });

/**
 * A month of tasks by due date, in weeks that start on the org's first day of the
 * week. A task dragged to another day, or moved with Alt and an arrow key, is due that day; `onDueMoved` is told, so
 * the tasks that follow it can move too. On narrow screens the month is a list of the days with tasks.
 */
export function CalendarView({
  project,
  holidays,
  onDueMoved,
}: {
  project?: number | "none";
  holidays: { date: string; name: string; yearly: boolean }[];
  onDueMoved: (task: Pick<Task, "id" | "title">, move: DueMove) => void;
}) {
  const [params, setParams] = useSearchParams();
  const today = orgTodayIso();
  const month = parseMonth(params.get("month"), today.slice(0, 7));
  const days = monthGrid(month, orgWeekStart());
  const from = days[0]?.iso ?? `${month}-01`;
  const to = days.at(-1)?.iso ?? from;
  const { data, isLoading, error } = useCalendarTasks(project, from, to);
  const move = useMoveDue();
  const { run } = useActionToast();
  const [dragged, setDragged] = useState<Task | null>(null);
  const narrow = useMediaQuery(NARROW);

  const goTo = (next: string | null) =>
    setParams(
      (prev) => {
        const out = new URLSearchParams(prev);
        if (next) out.set("month", next);
        else out.delete("month");
        return out;
      },
      { replace: true },
    );

  async function moveTo(task: Task, day: string) {
    if (!task.due || day === task.due) return;
    const due = task.due;
    const saved = await run(() => move.mutateAsync({ task: { ...task, due }, to: day }), `Due ${formatDay(day)}`);
    if (!saved) return;
    if (day < from || day > to) goTo(day.slice(0, 7));
    // The task is drawn again in its new day: the keyboard stays on it.
    requestAnimationFrame(() => document.querySelector<HTMLElement>(`[data-calendar-task="${task.id}"]`)?.focus());
    onDueMoved(task, { from: due, to: day });
  }

  if (isLoading) return <SkeletonList count={4} />;
  if (blockingError(error, data) || !data) return <QueryError error={error} what="Calendar" />;

  const byDay = new Map<string, Task[]>();
  for (const t of data.tasks) if (t.due) byDay.set(t.due, [...(byDay.get(t.due) ?? []), t]);
  const holidayNames = holidaysBetween(holidays, from, to);
  const working = new Set(orgWorkingDays());
  const moveBy = (task: Task, by: number) => task.due && void moveTo(task, fromDayNumber(dayNumber(task.due) + by));
  const weeks = Array.from({ length: days.length / 7 }, (_, w) => days.slice(w * 7, w * 7 + 7));

  return (
    <>
      <div className="mb-3 flex flex-wrap items-center gap-2">
        <h2 className="mr-auto text-lg font-semibold">{monthName(month)}</h2>
        <button
          type="button"
          className="btn btn-sm"
          onClick={() => goTo(addMonths(month, -1))}
          aria-label="Previous month"
        >
          <Icon name="chevronRight" className="size-4 rotate-180" />
        </button>
        <button type="button" className="btn btn-sm" disabled={month === today.slice(0, 7)} onClick={() => goTo(null)}>
          Today
        </button>
        <button type="button" className="btn btn-sm" onClick={() => goTo(addMonths(month, 1))} aria-label="Next month">
          <Icon name="chevronRight" className="size-4" />
        </button>
      </div>
      {data.total > data.tasks.length && (
        <p className="mb-3 text-[13px] text-warning">
          {data.total} tasks are due in these weeks: the first {MAX_SHOWN} are shown. Filter by project to see the rest.
        </p>
      )}
      {narrow ? (
        <CalendarAgenda
          days={days}
          byDay={byDay}
          today={today}
          holidays={holidayNames}
          busy={move.isPending}
          monthLabel={monthName(month)}
          onMove={moveBy}
        />
      ) : (
        <div role="table" aria-label={monthName(month)} className="card relative overflow-x-auto">
          <div className="min-w-[700px]">
            <div role="row" className="grid grid-cols-7 border-b border-line">
              {weeks[0]?.map((d) => (
                <div key={d.weekday} role="columnheader" className="px-2 py-1.5 text-xs font-medium text-muted">
                  {WEEKDAY_NAMES[d.weekday]}
                </div>
              ))}
            </div>
            {weeks.map((week) => (
              <div key={week[0]?.iso} role="row" className="grid grid-cols-7">
                {week.map((d) => (
                  <CalendarDayCell
                    key={d.iso}
                    day={d}
                    tasks={byDay.get(d.iso) ?? []}
                    today={d.iso === today}
                    off={!working.has(d.weekday) || holidayNames.has(d.iso)}
                    holiday={holidayNames.get(d.iso)}
                    dragged={dragged}
                    busy={move.isPending}
                    onDrag={setDragged}
                    onDrop={(task, day) => {
                      setDragged(null);
                      void moveTo(task, day);
                    }}
                    onMove={moveBy}
                  />
                ))}
              </div>
            ))}
          </div>
        </div>
      )}
      <p className="mt-3 text-xs text-muted">
        Tasks are shown on their due day.{" "}
        {narrow
          ? "Focus one and press Alt and an arrow key to change its due date"
          : "Drag one to another day, or focus it and press Alt and an arrow key, to change its due date"}
        ; its start date moves with it.
      </p>
    </>
  );
}
