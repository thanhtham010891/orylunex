import { parseDay } from "../../shared/lib/format";
import type { Task } from "../tasks";
import { CalendarTask } from "./CalendarTask";
import type { CalendarDay } from "./month";

const dayTitle = (iso: string) =>
  parseDay(iso).toLocaleDateString(undefined, { weekday: "short", month: "short", day: "numeric" });

/**
 * The month as a list, for narrow screens: each day of the month that has tasks or a holiday, and today, with all its
 * tasks. Tasks move from the keyboard as in the grid; there is no dragging.
 */
export function CalendarAgenda({
  days,
  byDay,
  today,
  holidays,
  busy,
  monthLabel,
  onMove,
}: {
  days: CalendarDay[];
  byDay: Map<string, Task[]>;
  today: string;
  holidays: Map<string, string>;
  busy: boolean;
  monthLabel: string;
  onMove: (task: Task, days: number) => void;
}) {
  const shown = days.filter((d) => d.inMonth && (byDay.has(d.iso) || holidays.has(d.iso) || d.iso === today));
  if (!shown.some((d) => byDay.has(d.iso)))
    return <p className="card px-4 py-6 text-center text-sm text-muted">Nothing is due in {monthLabel}.</p>;
  return (
    <ol aria-label={monthLabel} className="card divide-y divide-line">
      {shown.map((d) => {
        const tasks = byDay.get(d.iso) ?? [];
        const holiday = holidays.get(d.iso);
        return (
          <li key={d.iso} className="px-3 py-2" aria-label={`${dayTitle(d.iso)}${holiday ? `, ${holiday}` : ""}`}>
            <h3 className="flex items-center gap-2 text-xs font-medium text-muted">
              <span
                className={d.iso === today ? "rounded-full bg-primary px-2 text-on-fill" : undefined}
                aria-current={d.iso === today ? "date" : undefined}
              >
                {dayTitle(d.iso)}
              </span>
              {holiday && <span className="truncate">{holiday}</span>}
            </h3>
            {tasks.length > 0 ? (
              <ul className="mt-1 flex flex-col gap-1">
                {tasks.map((t) => (
                  <CalendarTask key={t.id} task={t} busy={busy} onMove={onMove} />
                ))}
              </ul>
            ) : (
              <p className="mt-1 text-xs text-muted">Nothing due.</p>
            )}
          </li>
        );
      })}
    </ol>
  );
}
