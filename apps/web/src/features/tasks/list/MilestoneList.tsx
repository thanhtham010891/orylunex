import { Link } from "react-router";
import { formatOrgDay } from "../../../shared/lib/format";
import { QueryError, SkeletonList } from "../../../shared/ui/Feedback";
import { Section } from "../../../shared/ui/Section";
import { Icon } from "../../../shared/ui/Icon";
import { useTaskPages } from "../api";
import { DueChip } from "../Chips";
import { blockerProgress } from "../format";
import type { Task } from "../types";

/**
 * The milestones of a project (or of Home) still to reach, the nearest first (each has a date); or those reached, the
 * latest first. Each with how many of the tasks leading to it are done.
 */
export function MilestoneList({ project, reached }: { project: number | "none"; reached?: boolean }) {
  const { tasks, total, isLoading, error, hasMore, more, loadingMore } = useTaskPages({
    type: "milestone",
    project,
    status: reached ? "done" : "open",
    sort: reached ? "completed_at" : "due",
    order: reached ? "desc" : "asc",
  });
  const title = reached ? "Reached" : "Upcoming";
  const id = reached ? "milestones-reached" : "milestones-upcoming";
  return (
    <Section id={id} icon={reached ? "check" : "diamond"} title={title} count={total || undefined} bodyClassName="">
      {isLoading ? (
        <div className="p-4">
          <SkeletonList count={2} />
        </div>
      ) : error ? (
        <div className="p-4">
          <QueryError error={error} what="Milestones" />
        </div>
      ) : tasks.length === 0 ? (
        <p className="px-4 py-3.5 text-[13px] text-muted">
          {reached ? "No milestone reached yet." : "No milestone ahead. Add one for a date the work leads to."}
        </p>
      ) : (
        <ul aria-labelledby={id} className="divide-y divide-line">
          {tasks.map((task) => (
            <MilestoneRow key={task.id} task={task} />
          ))}
        </ul>
      )}
      {hasMore && (
        <button type="button" className="btn btn-ghost m-2 w-[calc(100%-1rem)]" disabled={loadingMore} onClick={more}>
          {loadingMore ? "Loading…" : "Show more"}
        </button>
      )}
    </Section>
  );
}

function MilestoneRow({ task }: { task: Task }) {
  const { done, total } = blockerProgress(task);
  const reached = task.status === "done";
  return (
    <li
      data-id={task.id}
      className="relative flex flex-wrap items-center gap-x-4 gap-y-1.5 px-4 py-3 hover:bg-surface-2/60"
    >
      <Icon name="diamond" className={`size-4 shrink-0 ${reached ? "text-success" : "text-primary"}`} />
      <Link
        to={`/tasks/${task.id}`}
        className="min-w-0 flex-1 truncate text-sm font-medium after:absolute after:inset-0 hover:text-primary"
      >
        {task.title}
      </Link>
      <div className="flex w-full flex-wrap items-center gap-x-4 gap-y-1.5 pl-8 sm:w-auto sm:flex-nowrap sm:pl-0">
        {total && done === total && !reached ? (
          <span className="w-36 text-xs font-medium text-success">Ready to finish</span>
        ) : total ? (
          <div className="flex w-36 items-center gap-2" title="Tasks leading to this milestone that are done">
            <div className="h-1.5 flex-1 overflow-hidden rounded-full bg-surface-2" aria-hidden="true">
              <div
                className={`h-full rounded-full ${done === total ? "bg-success" : "bg-primary"}`}
                style={{ width: `${(done / total) * 100}%` }}
              />
            </div>
            <span className="text-xs text-muted tabular-nums" aria-label={`${done} of ${total} tasks done`}>
              {done}/{total}
            </span>
          </div>
        ) : (
          <span className="w-36 text-xs text-muted">No tasks linked</span>
        )}
        {reached ? (
          <span className="text-xs text-muted sm:w-48 sm:text-right">
            {task.completed_at ? `Reached ${formatOrgDay(task.completed_at)}` : "Reached"}
          </span>
        ) : (
          <span className="flex sm:w-48 sm:justify-end">
            <DueChip task={task} />
          </span>
        )}
      </div>
    </li>
  );
}
