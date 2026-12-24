import { memo, useLayoutEffect, useRef } from "react";
import { Link } from "react-router";
import { formatTime } from "../../../shared/lib/format";
import { Icon } from "../../../shared/ui/Icon";
import { TaskSessionLine } from "../../sessions";
import {
  AssigneeChip,
  BlockedChip,
  ColorDot,
  DueChip,
  MilestoneProgressChip,
  PriorityChip,
  TagLink,
  TaskListChip,
} from "../Chips";
import { StatusSelect } from "../StatusSelect";
import { TaskId } from "../TaskId";
import { isMilestone, isOpen } from "../format";
import type { Place, Task } from "../types";
import { DRAG_TYPE } from "./columns";

/**
 * One card of the board: draggable to another column; its status chip does the same from the keyboard. In a column of
 * one status (`quietStatus`) the chip shows only on hover or focus, and always on a phone or a touch screen: the column
 * names it. A resume date it shows ("On hold · until Dec 20") keeps it in view: the column does not say that.
 * Memoized: starting or ending a drag rendered every card again, about 750 ms for the 2230 cards of a board
 * of 12 statuses (TaskBoard.profile.test.tsx). `onDrag` and `onNudge` must be stable.
 */
export const BoardCard = memo(function BoardCard({
  task,
  showProject,
  pending,
  onDrag,
  column,
  above,
  below,
  onNudge,
  selected,
  onSelect,
  quietStatus = false,
}: {
  task: Task;
  showProject: boolean;
  pending: boolean;
  /** Called with the task when its drag starts, and with null when it ends. */
  onDrag: (task: Task | null) => void;
  /** The column's key when its cards are in the manual order: the card then has Move up and Move down. */
  column: string | null;
  /** The ids of the cards next to it, null at either end. */
  above: number | null;
  below: number | null;
  onNudge: (task: Task, to: string, place: Place) => void;
  /** Undefined unless the board is selecting tasks to change at once. */
  selected?: boolean;
  onSelect: (id: number) => void;
  quietStatus?: boolean;
}) {
  return (
    <li
      draggable={!pending}
      data-id={task.id}
      onDragStart={(e) => {
        e.dataTransfer.setData(DRAG_TYPE, String(task.id));
        e.dataTransfer.effectAllowed = "move";
        onDrag(task);
      }}
      onDragEnd={() => onDrag(null)}
      aria-busy={pending}
      data-selected={selected || undefined}
      className={`group relative cursor-grab data-selected:border-primary data-selected:bg-primary-soft/40 rounded-lg border border-line bg-surface p-2.5 shadow-sm transition-shadow hover:border-line-strong hover:shadow active:cursor-grabbing ${
        pending ? "opacity-60" : ""
      }`}
    >
      <div className="flex min-w-0 items-start gap-1.5">
        {selected !== undefined && (
          // The label's padding widens what a finger can hit around the 16 px box, without moving it.
          <label className="-m-1.5 mt-[-4px] flex shrink-0 cursor-pointer p-1.5">
            <input
              type="checkbox"
              checked={selected}
              aria-label={`Select "${task.title}"`}
              onChange={() => onSelect(task.id)}
              className="size-4 cursor-pointer accent-primary"
            />
          </label>
        )}
        <TaskId id={task.id} className="mt-0.5 text-xs" />
        {isMilestone(task) && (
          <span title="Milestone" className="mt-0.5 shrink-0 text-primary">
            <Icon name="diamond" className="size-3.5" />
            <span className="sr-only">Milestone:</span>
          </span>
        )}
        {task.schedule && (
          <span
            title={`Run #${task.schedule.run_no} of a schedule`}
            className="mt-px flex shrink-0 items-center gap-1 text-xs text-muted tabular-nums"
          >
            <Icon name="repeat" className="size-3.5 text-primary" />
            <span className="sr-only">Scheduled run</span>#{task.schedule.run_no}
            {task.due_at && <span title="Time of this run">· {formatTime(task.due_at, task.schedule_timezone)}</span>}
          </span>
        )}
        <Link
          to={`/tasks/${task.id}`}
          draggable={false}
          data-row-link
          className={`line-clamp-2 text-sm font-medium hover:text-primary ${isOpen(task) ? "" : "text-muted line-through"}`}
        >
          {task.title}
        </Link>
      </div>
      {((showProject && task.project) || task.tags.length > 0) && (
        <div className="mt-1 flex min-w-0 items-center gap-2 text-xs text-muted">
          {showProject && task.project && (
            <span className="flex shrink-0 items-center gap-1.5 text-fg-2">
              <ColorDot color={task.project.color} className="size-2" />
              {task.project.name}
            </span>
          )}
          {task.tags.length > 0 && (
            <span className="flex min-w-0 gap-1.5 truncate">
              {task.tags.map((t) => (
                <TagLink key={t} tag={t} className="hover:text-primary hover:underline" />
              ))}
            </span>
          )}
        </div>
      )}
      {task.assignee?.kind === "agent" && isOpen(task) && (
        <TaskSessionLine task={task.id} assignee={task.assignee.id} step className="mt-1" />
      )}
      <div className="mt-2 flex flex-wrap items-center gap-1.5">
        {quietStatus && !task.resume_on ? (
          <span className="hidden group-focus-within:contents group-hover:contents max-md:contents pointer-coarse:contents">
            <StatusSelect task={task} />
          </span>
        ) : (
          <StatusSelect task={task} />
        )}
        <BlockedChip task={task} />
        <TaskListChip task={task} />
        {isMilestone(task) && <MilestoneProgressChip task={task} />}
        <AssigneeChip assignee={task.assignee} />
        <DueChip task={task} />
        <PriorityChip priority={task.priority} />
        {column !== null && (
          <MoveButtons
            title={task.title}
            pending={pending}
            above={above}
            below={below}
            onMove={(place) => onNudge(task, column, place)}
          />
        )}
      </div>
    </li>
  );
});

/** Move up and Move down: what dragging does, from the keyboard and on a phone. At an end of the column the button
 * stays, marked as disabled, so the focus is not lost there. */
function MoveButtons({
  title,
  pending,
  above,
  below,
  onMove,
}: {
  title: string;
  pending: boolean;
  above: number | null;
  below: number | null;
  onMove: (place: Place) => void;
}) {
  const pressed = useRef<HTMLButtonElement | null>(null);
  // Moving the card in the page can take the focus off the button just pressed: put it back.
  useLayoutEffect(() => {
    pressed.current?.focus();
    pressed.current = null;
  }, [above, below]);
  const button = (label: string, icon: "arrowUp" | "arrowDown", place: Place | null) => (
    <button
      type="button"
      aria-label={`Move "${title}" ${label}`}
      title={`Move ${label}`}
      aria-disabled={place === null || pending}
      className="btn btn-ghost btn-icon size-7 aria-disabled:cursor-default md:size-6 aria-disabled:opacity-40"
      onClick={(e) => {
        if (place === null || pending) return;
        pressed.current = e.currentTarget;
        onMove(place);
      }}
    >
      <Icon name={icon} className="size-3.5" />
    </button>
  );
  return (
    <div className="flex transition-opacity max-md:ml-auto md:absolute md:-top-4 md:right-2 md:rounded-lg md:border md:border-line md:bg-surface md:opacity-0 md:shadow-sm md:group-focus-within:opacity-100 md:group-hover:opacity-100">
      {button("up", "arrowUp", above === null ? null : { before: above })}
      {button("down", "arrowDown", below === null ? null : { after: below })}
    </div>
  );
}
