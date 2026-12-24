import { Link } from "react-router";
import { Icon } from "../../shared/ui/Icon";
import { isDone, isOpen } from "./format";
import type { TaskStatus } from "./types";

/** A task at the other end of a link: a blocker, a task it blocks, or a mention either way. */
export interface LinkedTask {
  id: number;
  title: string;
  status: TaskStatus;
  /** Only a mention can name a task in the trash; it then shows as text, not a link. */
  in_trash?: boolean;
}

/**
 * One linked task in a task's Links tab: its status, title (a link) and number. `alert` marks an unfinished one
 * that matters (a blocker); `warning` adds a chip; `onRemove` adds a button that shows on hover or focus.
 */
export function TaskLinkRow({
  task,
  alert = false,
  warning,
  onRemove,
  removeLabel,
}: {
  task: LinkedTask;
  alert?: boolean;
  warning?: string;
  onRemove?: () => void;
  removeLabel?: string;
}) {
  const done = isDone(task);
  return (
    <li className="group flex min-h-8 items-center gap-2 rounded-md px-2 hover:bg-surface-2">
      <Icon
        name={done ? "checkCircle" : "circle"}
        className={`size-4 shrink-0 ${done ? "text-success" : alert ? "text-warning" : "text-muted"}`}
      />
      {task.in_trash ? (
        <span className="flex-1 truncate text-[13px] text-muted">{task.title} (in trash)</span>
      ) : (
        <Link
          to={`/tasks/${task.id}`}
          className={`flex-1 truncate text-[13px] hover:text-primary ${isOpen(task) ? "" : "text-muted line-through"}`}
        >
          {task.title}
        </Link>
      )}
      {warning && (
        <span className="chip border-warning/30 bg-warning-soft text-warning" title={warning}>
          <Icon name="calendar" className="size-3" />
          Date conflict
        </span>
      )}
      <span className="font-mono text-xs text-muted tabular-nums">#{task.id}</span>
      {onRemove ? (
        <button
          type="button"
          className="btn btn-quiet-danger btn-icon size-6 opacity-0 group-focus-within:opacity-100 group-hover:opacity-100 max-md:opacity-100"
          aria-label={removeLabel}
          title="Remove"
          onClick={onRemove}
        >
          <Icon name="x" className="size-3.5" />
        </button>
      ) : (
        <span aria-hidden="true" className="size-6" />
      )}
    </li>
  );
}
