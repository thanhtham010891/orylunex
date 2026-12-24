import { Link } from "react-router";
import { Icon } from "../../shared/ui/Icon";
import { isMilestone, isOpen, isRun, type Task } from "../tasks";

export const DRAG_TYPE = "application/x-orylunex-calendar-task";

/** Days a task moves by with Alt and an arrow key: a day sideways, a week up or down. */
const KEY_DAYS: Record<string, number> = { ArrowLeft: -1, ArrowRight: 1, ArrowUp: -7, ArrowDown: 7 };

/**
 * A task on its due day: a link to it, which can be dragged to another day, or moved from the keyboard with Alt and
 * the arrow keys. Without `onDrag` (the list on narrow screens) it cannot be dragged, and is taller, for a finger. A
 * run is only a link: its dates belong to its schedule.
 */
export function CalendarTask({
  task,
  busy,
  onDrag,
  onMove,
}: {
  task: Task;
  busy: boolean;
  onDrag?: (task: Task | null) => void;
  /** Moves the task by this many days. */
  onMove: (task: Task, days: number) => void;
}) {
  const open = isOpen(task);
  const movable = !isRun(task);
  const drag = movable ? onDrag : undefined;
  return (
    <li className={busy ? "opacity-60" : undefined}>
      {/* The link itself is dragged: it fills its row, so a drag always starts on it. */}
      <Link
        to={`/tasks/${task.id}`}
        draggable={drag !== undefined && !busy}
        onDragStart={(e) => {
          if (!drag) return;
          e.dataTransfer.setData(DRAG_TYPE, String(task.id));
          e.dataTransfer.effectAllowed = "move";
          drag(task);
        }}
        onDragEnd={() => drag?.(null)}
        data-calendar-task={task.id}
        aria-keyshortcuts={movable ? "Alt+ArrowLeft Alt+ArrowRight Alt+ArrowUp Alt+ArrowDown" : undefined}
        title={
          movable
            ? `${task.title}. ${drag ? "Drag it to another day, or press" : "Press"} Alt and an arrow key to move it.`
            : task.title
        }
        onKeyDown={(e) => {
          const days = KEY_DAYS[e.key];
          if (!movable || !e.altKey || days === undefined || busy) return;
          e.preventDefault();
          onMove(task, days);
        }}
        className={`flex min-w-0 items-center gap-1 rounded hover:bg-surface-3 ${
          drag ? "cursor-grab px-1.5 py-0.5 text-xs leading-5 active:cursor-grabbing" : "px-2 py-1.5 text-sm"
        } ${
          !open ? "text-muted line-through" : task.overdue ? "bg-danger-soft text-danger" : "bg-primary-soft text-fg"
        }`}
      >
        {isMilestone(task) && <Icon name="diamond" className="size-3 shrink-0 text-primary" />}
        {task.due_time && <span className="shrink-0 tabular-nums text-muted">{task.due_time}</span>}
        <span className="truncate">{task.title}</span>
        {isMilestone(task) && <span className="sr-only">(milestone)</span>}
        {task.overdue && <span className="sr-only">(overdue)</span>}
      </Link>
    </li>
  );
}
