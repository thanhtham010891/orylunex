import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { Breadcrumbs } from "../../../shared/ui/Feedback";
import { Icon } from "../../../shared/ui/Icon";
import { BlockedChip, ColorDot, DueChip, MilestoneChip } from "../Chips";
import { dueLabel, isDone, isMilestone, isOpen } from "../format";
import type { Task } from "../types";
import { TaskId } from "../TaskId";
import { useInlineEdit } from "../../../shared/ui/useInlineEdit";
import { TrashTaskDialog } from "../TrashTaskDialog";
import { useTaskActions } from "../useTaskActions";
import { InlineText } from "./InlineText";

/** The top of a task's page: where it belongs, its title, what warns (milestone, run, blocked, due soon or late: the
 * rest is in Properties), Done (or Reopen), and Delete (or its schedule for a run). */
export function TaskHeader({ task }: { task: Task }) {
  const { toggleDone, busy } = useTaskActions();
  const [confirmTrash, setConfirmTrash] = useState(false);
  const title = useInlineEdit();
  const navigate = useNavigate();
  const home = task.project ? `/projects/${task.project.id}` : "/";
  return (
    <>
      <Breadcrumbs
        items={[
          task.project
            ? {
                label: (
                  <>
                    <ColorDot color={task.project.color} className="size-2" />
                    <span className="truncate">{task.project.name}</span>
                  </>
                ),
                to: home,
              }
            : { label: "Home", to: home },
          ...(task.schedule ? [{ label: "Schedule", to: `/schedules/${task.schedule.id}` }] : []),
          { label: task.schedule ? `Run #${task.schedule.run_no}` : `Task #${task.id}` },
        ]}
      />

      <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
        {/* On a phone, the actions go under the title. */}
        <div className="min-w-0 flex-1 max-sm:basis-full">
          {title.editing ? (
            <InlineText task={task} field="title" onClose={title.close} />
          ) : (
            <div className="group flex items-start gap-1.5">
              <TaskId id={task.id} className="text-[22px] leading-tight" />
              <h1
                className={`text-[22px] leading-tight font-semibold tracking-tight break-words ${isOpen(task) ? "" : "text-muted line-through"}`}
              >
                {task.title}
              </h1>
              <button
                ref={title.button}
                type="button"
                className="btn btn-ghost btn-icon size-7 shrink-0 opacity-60 group-hover:opacity-100 focus-visible:opacity-100"
                aria-label="Edit title"
                title="Edit title"
                onClick={title.open}
              >
                <Icon name="edit" className="size-3.5" />
              </button>
            </div>
          )}
          <div className="mt-2 flex flex-wrap gap-1.5">
            {isMilestone(task) && <MilestoneChip />}
            {task.schedule && (
              <Link
                to={`/schedules/${task.schedule.id}`}
                className="chip border-primary/30 bg-primary-soft text-primary hover:border-primary/60"
              >
                <Icon name="repeat" className="size-3" />
                Run #{task.schedule.run_no}
              </Link>
            )}
            <BlockedChip task={task} />
            {dueLabel(task)?.tone !== "normal" && <DueChip task={task} />}
          </div>
        </div>
        <div className="flex flex-wrap gap-2">
          {(isOpen(task) || isDone(task)) && (
            <button
              type="button"
              className={isDone(task) ? "btn" : "btn btn-primary"}
              disabled={busy}
              onClick={() => void toggleDone(task)}
            >
              <Icon name={isDone(task) ? "rotate" : "check"} className="size-4" />
              {isDone(task) ? "Reopen" : "Mark as done"}
            </button>
          )}
          {task.schedule ? (
            <Link to={`/schedules/${task.schedule.id}`} className="btn btn-ghost">
              <Icon name="repeat" className="size-4" />
              Schedule
            </Link>
          ) : (
            <button type="button" className="btn btn-ghost-danger" onClick={() => setConfirmTrash(true)}>
              <Icon name="trash" className="size-4" />
              Delete
            </button>
          )}
        </div>
      </div>
      {confirmTrash && (
        <TrashTaskDialog
          task={task}
          onClose={() => setConfirmTrash(false)}
          onTrashed={() => void navigate(task.project ? `${home}/tasks` : home)}
        />
      )}
    </>
  );
}
