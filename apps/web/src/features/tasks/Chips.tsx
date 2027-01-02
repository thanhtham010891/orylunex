import type { ReactNode } from "react";
import { Link, useLocation } from "react-router";
import { Icon, type IconName } from "../../shared/ui/Icon";
import { PROJECT_COLORS, type ProjectColor, type ProjectSummary } from "../projects";
import {
  PRIORITY_LABEL,
  STATUS_LABEL,
  blockerProgress,
  dueLabel,
  isOpen,
  statusText,
  taskListProgress,
} from "./format";
import type { Priority, StatusInfo, Task, TaskStatus } from "./types";

/** The color and the name of a project, as the way to it. */
export const ProjectName = ({ project: { color, name } }: { project: { color: ProjectColor; name: string } }) => (
  <>
    <ColorDot color={color} className="size-2" />
    <span className="truncate">{name}</span>
  </>
);

export function ColorDot({ color, className = "size-2.5" }: { color: ProjectColor; className?: string }) {
  return (
    <span
      aria-hidden="true"
      className={`inline-block shrink-0 rounded-full ${className}`}
      style={{ background: PROJECT_COLORS[color] ?? PROJECT_COLORS.indigo }}
    />
  );
}

const PRIORITY_TONE: Record<Priority, string> = {
  high: "text-danger",
  medium: "text-warning",
  low: "text-info",
};

/** Three bars, filled according to the priority level. */
function PriorityBars({ priority }: { priority: Priority }) {
  const level = { low: 1, medium: 2, high: 3 }[priority];
  return (
    <svg viewBox="0 0 12 12" aria-hidden="true" className="size-3 shrink-0 fill-current">
      {[0, 1, 2].map((i) => (
        <rect
          key={i}
          x={1 + i * 4}
          y={8 - i * 3}
          width="2.5"
          height={3 + i * 3}
          rx="0.8"
          opacity={i < level ? 1 : 0.25}
        />
      ))}
    </svg>
  );
}

export function PriorityChip({ priority, children }: { priority: Priority; children?: ReactNode }) {
  return (
    <span className={`chip ${PRIORITY_TONE[priority]}`} title={`${PRIORITY_LABEL[priority]} priority`}>
      <PriorityBars priority={priority} />
      <span className="text-fg-2">{PRIORITY_LABEL[priority]}</span>
      {children}
    </span>
  );
}

const DUE_TONE = {
  overdue: "border-danger/30 bg-danger-soft text-danger",
  soon: "border-warning/30 bg-warning-soft text-warning",
  normal: "",
};

export function DueChip({ task }: { task: Pick<Task, "due" | "status" | "overdue"> & { due_time?: string | null } }) {
  const due = dueLabel(task);
  if (!due) return null;
  return (
    <span className={`chip ${DUE_TONE[due.tone]}`}>
      <Icon name="calendar" className="size-3" />
      {due.text}
    </span>
  );
}

export function TagChip({ tag }: { tag: string }) {
  return (
    <span className="chip text-fg-2">
      <span className="text-muted">#</span>
      {tag}
    </span>
  );
}

/**
 * A tag that opens the tasks that have it: in the list it is shown in, added to its view and other filters (the search
 * box then shows it), or among all tasks when `everywhere` (on a task's page).
 */
export function TagLink({ tag, everywhere, className }: { tag: string; everywhere?: boolean; className?: string }) {
  const { pathname, search } = useLocation();
  const params = new URLSearchParams(everywhere ? "" : search);
  if (!params.getAll("tag").includes(tag)) params.append("tag", tag);
  return (
    <Link
      to={{ pathname: everywhere ? "/tasks" : pathname, search: `?${params}` }}
      draggable={false}
      aria-label={`Tasks tagged ${tag}`}
      className={className}
    >
      <span className="text-muted">#</span>
      {tag}
    </Link>
  );
}

export function BlockedChip({ task }: { task: Pick<Task, "blocked_by" | "status"> }) {
  if (!isOpen(task) || task.blocked_by.open === 0) return null;
  return (
    <span
      className="chip border-warning/30 bg-warning-soft text-warning"
      title={`Waiting for ${task.blocked_by.open} unfinished task${task.blocked_by.open === 1 ? "" : "s"}`}
    >
      <Icon name="lock" className="size-3" />
      Blocked
    </span>
  );
}

/** Who the task is assigned to: a person or an agent. */
export function AssigneeChip({ assignee }: { assignee: Task["assignee"] }) {
  if (!assignee) return null;
  const who = assignee.kind === "agent" ? "agent" : "person";
  return (
    <span className="chip max-w-32 text-fg-2" title={`Assigned to ${assignee.name} (${who})`}>
      <span className="truncate">@{assignee.name}</span>
    </span>
  );
}

export function AttachmentChip({ count }: { count: number }) {
  if (!count) return null;
  return (
    <span className="chip" aria-label={`${count} attachment${count === 1 ? "" : "s"}`} title="Attachments">
      <Icon name="paperclip" className="size-3" />
      {count}
    </span>
  );
}

export function ProjectChip({ project, link = false }: { project: ProjectSummary; link?: boolean }) {
  const content = (
    <>
      <ColorDot color={project.color} className="size-2" />
      {project.name}
    </>
  );
  return link ? (
    <Link to={`/projects/${project.id}`} className="chip text-fg hover:border-line-strong hover:bg-surface-2">
      {content}
    </Link>
  ) : (
    <span className="chip text-fg">{content}</span>
  );
}

export const STATUS_TONE: Record<TaskStatus, string> = {
  open: "",
  in_progress: "border-info/30 bg-info-soft text-info",
  pending: "border-warning/30 bg-warning-soft text-warning",
  done: "border-success/30 bg-success-soft text-success",
  missed: "border-danger/30 bg-danger-soft text-danger",
  skipped: "text-muted",
};

export const STATUS_ICON: Record<TaskStatus, IconName> = {
  open: "circle",
  in_progress: "halfCircle",
  pending: "pause",
  done: "checkCircle",
  missed: "circle",
  skipped: "circle",
};

/** The status of a task: the tone and icon of its category, the name of its project status when it has one. */
export function StatusChip({
  status,
  info,
  resumeOn,
}: {
  status: TaskStatus;
  info?: StatusInfo | null;
  resumeOn?: string | null;
}) {
  return (
    <span className={`chip ${STATUS_TONE[status]}`} title={info ? `${info.name} (${STATUS_LABEL[status]})` : undefined}>
      <Icon name={STATUS_ICON[status]} className="size-3" />
      {statusText({ status, status_info: info ?? null, resume_on: resumeOn })}
    </span>
  );
}

export function MilestoneChip() {
  return (
    <span className="chip border-primary/30 bg-primary-soft text-primary">
      <Icon name="diamond" className="size-3" />
      Milestone
    </span>
  );
}

/** "3/8 done": finished blocking tasks of a milestone. */
export function MilestoneProgressChip({ task }: { task: Pick<Task, "blocked_by"> }) {
  const { done, total } = blockerProgress(task);
  if (!total) return null;
  return (
    <span
      className={`chip tabular-nums ${done === total ? "text-success" : ""}`}
      aria-label={`${done} of ${total} tasks leading to this milestone done`}
      title="Tasks leading to this milestone"
    >
      <Icon name="link" className="size-3" />
      {done}/{total}
    </span>
  );
}

/** Progress of the task list in the description. */
export function TaskListChip({ task }: { task: Pick<Task, "description"> }) {
  const progress = taskListProgress(task.description);
  if (!progress.total) return null;
  const complete = progress.done === progress.total;
  return (
    <span
      className={`chip tabular-nums ${complete ? "text-success" : ""}`}
      aria-label={`${progress.done} of ${progress.total} steps done`}
    >
      <Icon name="checklist" className="size-3" />
      {progress.done}/{progress.total}
    </span>
  );
}
