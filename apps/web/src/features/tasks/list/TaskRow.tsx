import { memo, Suspense, useRef, useState } from "react";
import { Link } from "react-router";
import { formatTime } from "../../../shared/lib/format";
import { Icon } from "../../../shared/ui/Icon";
import { code, loadable } from "../../../shared/ui/loadable";
import { TaskId } from "../TaskId";
import { TrashTaskDialog } from "../TrashTaskDialog";
import {
  AssigneeChip,
  AttachmentChip,
  BlockedChip,
  ColorDot,
  DueChip,
  MilestoneProgressChip,
  PriorityChip,
  StatusChip,
  TagLink,
  TaskListChip,
} from "../Chips";
import { isDone, isMilestone, isOpen, isRun, plainPreview } from "../format";
import type { Task } from "../types";
import { useTaskActions } from "../useTaskActions";
import { keepListFocus } from "./useListKeys";

// Shown when asked for: not part of the first visit.
const SkipRunDialog = loadable(
  code(() => import("./SkipRunDialog")),
  (m) => m.SkipRunDialog,
);

/**
 * One task in a list: its number, title with project and tags, metadata columns and hover actions (Done among them).
 * Memoized: each key typed in the search box rendered all 200 rows of a full page again, about 160 ms
 * (TaskList.profile.test.tsx).
 */
export const TaskRow = memo(function TaskRow({
  task,
  showProject,
  selected,
  onSelect,
}: {
  task: Task;
  showProject: boolean;
  /** Undefined unless the list is selecting tasks to change at once. */
  selected?: boolean;
  onSelect?: (id: number) => void;
}) {
  const { toggleDone } = useTaskActions();
  const [confirmTrash, setConfirmTrash] = useState(false);
  const [confirmSkip, setConfirmSkip] = useState(false);
  const skipButton = useRef<HTMLButtonElement>(null);

  // Beside the title, or on a phone, where it needs the width, among the other chips: one of the two is not displayed,
  // so a screen reader hears them once.
  const marked = task.status !== "open" || task.blocked_by.open > 0;
  const marks = (
    <>
      {task.status !== "open" && <StatusChip status={task.status} info={task.status_info} resumeOn={task.resume_on} />}
      <BlockedChip task={task} />
    </>
  );

  return (
    <li
      data-id={task.id}
      data-selected={selected || undefined}
      className="group relative flex items-center gap-x-3 gap-y-1.5 px-4 py-2.5 transition-colors hover:bg-surface-2/60 has-[a[data-row-link]:focus-visible]:bg-primary-soft/60 data-selected:bg-primary-soft/40 max-sm:flex-wrap"
    >
      {selected !== undefined && (
        // The label's padding widens what a finger can hit around the 16 px box, without moving it.
        <label className="relative z-[1] -m-2 flex shrink-0 cursor-pointer p-2">
          <input
            type="checkbox"
            checked={selected}
            aria-label={`Select "${task.title}"`}
            onChange={() => onSelect?.(task.id)}
            className="size-4 cursor-pointer accent-primary"
          />
        </label>
      )}
      <TaskId id={task.id} className="min-w-[4ch] text-left text-xs" />

      <div className="min-w-0 flex-1">
        <div className="flex min-w-0 items-center gap-2">
          {isMilestone(task) && (
            <span title="Milestone" className="shrink-0 text-primary">
              <Icon name="diamond" className="size-3.5" />
              <span className="sr-only">Milestone:</span>
            </span>
          )}
          {task.schedule && (
            <span
              title={`Run #${task.schedule.run_no} of a schedule`}
              className="flex shrink-0 items-center gap-1 text-xs text-muted tabular-nums"
            >
              <Icon name="repeat" className="size-3.5 text-primary" />
              <span className="sr-only">Scheduled run</span>#{task.schedule.run_no}
              {task.due_at && <span title="Time of this run">· {formatTime(task.due_at, task.schedule_timezone)}</span>}
            </span>
          )}
          <Link
            to={`/tasks/${task.id}`}
            data-row-link
            className={`text-sm max-sm:line-clamp-2 sm:truncate font-medium after:absolute after:inset-0 hover:text-primary ${
              isOpen(task) ? "" : "text-fg-2 line-through decoration-muted/60"
            }`}
          >
            {task.title}
          </Link>
          {marked && <span className="contents max-sm:hidden">{marks}</span>}
        </div>
        {((showProject && task.project) || task.tags.length > 0 || task.description) && (
          <div className="mt-0.5 flex min-w-0 items-center gap-2 text-xs text-muted">
            {showProject && task.project && (
              <span className="flex shrink-0 items-center gap-1.5 text-fg-2">
                <ColorDot color={task.project.color} className="size-2" />
                {task.project.name}
              </span>
            )}
            {task.tags.length > 0 && (
              // Above the title link, which covers the row.
              <span className="relative z-[1] flex shrink-0 gap-1.5">
                {task.tags.map((t) => (
                  <TagLink key={t} tag={t} className="hover:text-primary hover:underline" />
                ))}
              </span>
            )}
            {task.description && <span className="truncate">{plainPreview(task.description)}</span>}
          </div>
        )}
      </div>

      {/* On a phone: a line of its own under the title. */}
      <div className="flex shrink-0 items-center gap-1.5 max-sm:order-last max-sm:w-full max-sm:flex-wrap max-sm:pl-[41px]">
        {marked && <span className="contents sm:hidden">{marks}</span>}
        <TaskListChip task={task} />
        {isMilestone(task) && <MilestoneProgressChip task={task} />}
        <AttachmentChip count={task.attachments} />
        <AssigneeChip assignee={task.assignee} />
        <DueChip task={task} />
        <PriorityChip priority={task.priority} />
      </div>

      <div className="relative z-[1] flex shrink-0 gap-0.5 opacity-0 transition-opacity group-focus-within:opacity-100 group-hover:opacity-100 max-md:opacity-100">
        <button
          type="button"
          className="btn btn-ghost btn-icon size-7"
          aria-label={`Mark "${task.title}" as ${isDone(task) ? "open" : "done"}`}
          title={isDone(task) ? "Reopen" : "Mark as done"}
          onClick={(event) => void toggleDone(task).then(keepListFocus(event.currentTarget))}
        >
          <Icon name={isDone(task) ? "rotate" : "check"} className="size-4" />
        </button>
        <Link
          to={`/tasks/${task.id}/edit`}
          className="btn btn-ghost btn-icon size-7"
          aria-label={`Edit "${task.title}"`}
          title="Edit"
        >
          <Icon name="edit" className="size-4" />
        </Link>
        {isRun(task) ? (
          isOpen(task) && (
            <button
              ref={skipButton}
              type="button"
              className="btn btn-ghost btn-icon size-7"
              aria-label={`Skip "${task.title}"`}
              title="Skip this run"
              onClick={() => setConfirmSkip(true)}
            >
              <Icon name="skip" className="size-4" />
            </button>
          )
        ) : (
          <button
            type="button"
            className="btn btn-quiet-danger btn-icon size-7 max-sm:hidden"
            aria-label={`Delete "${task.title}"`}
            title="Move to trash"
            onClick={() => setConfirmTrash(true)}
          >
            <Icon name="trash" className="size-4" />
          </button>
        )}
      </div>
      {/* Mounted only while it asks: a page holds up to 200 rows. */}
      {confirmTrash && <TrashTaskDialog task={task} onClose={() => setConfirmTrash(false)} />}
      {confirmSkip && (
        <Suspense fallback={null}>
          <SkipRunDialog task={task} from={skipButton.current} onClose={() => setConfirmSkip(false)} />
        </Suspense>
      )}
    </li>
  );
});
