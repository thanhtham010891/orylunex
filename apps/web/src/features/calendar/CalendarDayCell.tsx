import { useState } from "react";
import { formatDay } from "../../shared/lib/format";
import type { Task } from "../tasks";
import { CalendarTask, DRAG_TYPE } from "./CalendarTask";
import type { CalendarDay } from "./month";

/** Tasks a day shows before "+N more": a week row stays about as tall as the others. */
export const FIRST_TASKS = 3;

/** One day of the month: its number, its holiday, its tasks; a place to drop a task. */
export function CalendarDayCell({
  day,
  tasks,
  today,
  off,
  holiday,
  dragged,
  busy,
  onDrag,
  onDrop,
  onMove,
}: {
  day: CalendarDay;
  tasks: Task[];
  today: boolean;
  /** Not a working day. */
  off: boolean;
  holiday: string | undefined;
  dragged: Task | null;
  busy: boolean;
  onDrag: (task: Task | null) => void;
  onDrop: (task: Task, day: string) => void;
  onMove: (task: Task, days: number) => void;
}) {
  const [all, setAll] = useState(false);
  const [over, setOver] = useState(false);
  const shown = all ? tasks : tasks.slice(0, FIRST_TASKS);
  const accepts = (types: readonly string[]) =>
    dragged !== null && dragged.due !== day.iso && types.includes(DRAG_TYPE);

  return (
    <div
      role="cell"
      aria-label={`${formatDay(day.iso)}${holiday ? `, ${holiday}` : ""}${tasks.length ? `, ${tasks.length} due` : ""}`}
      onDragOver={(e) => {
        if (!accepts(e.dataTransfer.types)) return;
        e.preventDefault();
        e.dataTransfer.dropEffect = "move";
        setOver(true);
      }}
      onDragLeave={() => setOver(false)}
      onDrop={(e) => {
        e.preventDefault();
        setOver(false);
        if (dragged && e.dataTransfer.getData(DRAG_TYPE) === String(dragged.id)) onDrop(dragged, day.iso);
      }}
      className={`flex min-h-28 min-w-0 flex-col gap-1 border-r border-b border-line p-1.5 ${
        over ? "bg-primary-soft" : off ? "bg-surface-2/70" : ""
      } ${day.inMonth ? "" : "text-muted"}`}
    >
      <div className="flex items-center gap-1.5 text-xs">
        <span
          className={`grid size-6 place-items-center rounded-full tabular-nums ${
            today ? "bg-primary font-bold text-on-fill" : day.inMonth ? "font-medium" : ""
          }`}
          aria-current={today ? "date" : undefined}
        >
          {day.day}
        </span>
        {holiday && (
          <span className="truncate text-[11px] text-muted" title={holiday}>
            {holiday}
          </span>
        )}
      </div>
      {tasks.length > 0 && (
        <ul className="flex min-w-0 flex-col gap-0.5">
          {shown.map((t) => (
            <CalendarTask key={t.id} task={t} busy={busy} onDrag={onDrag} onMove={onMove} />
          ))}
        </ul>
      )}
      {tasks.length > FIRST_TASKS && (
        <button
          type="button"
          className="self-start rounded px-1.5 text-[11px] font-medium text-muted hover:bg-surface-3 hover:text-fg"
          aria-expanded={all}
          onClick={() => setAll(!all)}
        >
          {all ? "Show fewer" : `+${tasks.length - FIRST_TASKS} more`}
        </button>
      )}
    </div>
  );
}
