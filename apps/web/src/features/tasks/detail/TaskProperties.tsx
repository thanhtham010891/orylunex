import type { ReactNode } from "react";
import { Link } from "react-router";
import { formatDateTime } from "../../../shared/lib/format";
import { Icon } from "../../../shared/ui/Icon";
import { PanelHead } from "../../../shared/ui/PanelHead";
import { TaskSessionLine } from "../../sessions";
import { ProjectChip, TagLink } from "../Chips";
import { isDone, isMilestone, isOpen } from "../format";
import { NotSeen } from "../LeftToPeople";
import { ResumeDate } from "../ResumeDate";
import { StatusSelect } from "../StatusSelect";
import type { DueMove, Task } from "../types";
import { AssigneeSelect } from "./AssigneeSelect";
import { EditableDate } from "./EditableDate";
import { PrioritySelect } from "./PrioritySelect";

function Prop({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="grid grid-cols-[84px_minmax(0,1fr)] items-start gap-2 py-2">
      <dt className="pt-0.5 text-[13px] text-muted">{label}</dt>
      <dd className="flex min-w-0 flex-wrap gap-1 text-[13px] [&_.chip]:h-auto [&_.chip]:min-h-[22px] [&_.chip]:max-w-full [&_.chip]:py-0.5 [&_.chip]:whitespace-normal [&_.chip]:[overflow-wrap:anywhere]">
        {children}
      </dd>
    </div>
  );
}

/** The side panel of a task: its status, resume date, priority, assignee and dates, which are changed here, and its schedule,
 * project, tags and times. `onDueMoved` is told when the due date is changed here. `waiting`: under the
 * status, what the page says waits for a decision. `agents`: the ids of those that can be given the task, if known. */
export function TaskProperties({
  task,
  onDueMoved,
  waiting,
  agents,
  className = "",
}: {
  task: Task;
  onDueMoved?: (move: DueMove) => void;
  waiting?: ReactNode;
  agents?: number[];
  className?: string;
}) {
  const done = isDone(task);
  return (
    <aside aria-labelledby="props-heading" className={`card px-4 pt-5 pb-2 lg:sticky lg:top-6 ${className}`}>
      {/* The form changes every field, the tags and times too, which are only shown here. */}
      <PanelHead
        padded
        id="props-heading"
        icon="list"
        title="Properties"
        actions={
          <Link to={`/tasks/${task.id}/edit`} className="btn btn-ghost btn-sm -mr-2" aria-label="Edit every field">
            <Icon name="edit" className="size-3.5" />
            Edit
          </Link>
        }
      />
      <dl className="mt-1 divide-y divide-line">
        <Prop label="Status">
          <StatusSelect task={task} />
          {waiting}
        </Prop>
        {task.status === "pending" && (
          <Prop label="Resume on">
            <ResumeDate task={task} />
          </Prop>
        )}
        {task.schedule && (
          <Prop label="Schedule">
            <Link to={`/schedules/${task.schedule.id}`} className="chip text-fg hover:bg-surface-2">
              <Icon name="repeat" className="size-3" />
              Run #{task.schedule.run_no}
            </Link>
          </Prop>
        )}
        <Prop label="Project">
          {task.project ? (
            <ProjectChip project={task.project} link />
          ) : (
            <Link to="/" className="chip hover:bg-surface-2">
              <Icon name="home" className="size-3" />
              Home
            </Link>
          )}
        </Prop>
        <Prop label="Priority">
          <PrioritySelect task={task} />
        </Prop>
        <Prop label="Assignee">
          <AssigneeSelect task={task} agents={agents} />
          {!task.assignee && isOpen(task) && <NotSeen task={task} />}
          {task.assignee?.kind === "agent" && isOpen(task) && (
            <TaskSessionLine task={task.id} assignee={task.assignee.id} className="w-full" />
          )}
        </Prop>
        {!isMilestone(task) && (
          <Prop label="Start date">
            <EditableDate task={task} field="start" />
          </Prop>
        )}
        <Prop label={isMilestone(task) ? "Date" : "Due date"}>
          <EditableDate task={task} field="due" onDueMoved={onDueMoved} />
        </Prop>
        {task.due_at && <Prop label="Time">{formatDateTime(task.due_at, task.schedule_timezone)}</Prop>}
        <Prop label="Tags">
          {task.tags.length ? (
            task.tags.map((t) => (
              <TagLink key={t} tag={t} everywhere className="chip text-fg-2 hover:border-primary/40" />
            ))
          ) : (
            <span className="text-muted">None</span>
          )}
        </Prop>
        {task.completed_at && <Prop label={done ? "Completed" : "Closed"}>{formatDateTime(task.completed_at)}</Prop>}
        <Prop label="Created">{formatDateTime(task.created_at)}</Prop>
        <Prop label="Updated">{formatDateTime(task.updated_at)}</Prop>
      </dl>
    </aside>
  );
}
