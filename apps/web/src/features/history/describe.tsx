import type { ReactNode } from "react";
import type { ShownFiles } from "../../shared/lib/fileLinks";
import { formatBytes, formatDay } from "../../shared/lib/format";
import { Quoted as Q, type DescribedEvent } from "../../shared/ui/ActivityTimeline";
import { PRIORITY_LABEL, STATUS_LABEL } from "../tasks";
import { Collapsible } from "../../shared/ui/Collapsible";
import { Markdown } from "../../shared/ui/Markdown";
import type { AgentOf, MentionOf } from "./describeWithTasks";
import type { TaskChanges, TaskEvent } from "./types";

const dayOrNone = (d: string | null) => (d ? formatDay(d) : "none");
const timeOrNone = (t: string | null) => t ?? "none";
const tagsOrNone = (t: string[]) => (t.length ? t.join(", ") : "none");

/** One line per changed field of an `updated` event. */
function describeChanges(c: TaskChanges): ReactNode[] {
  const lines: ReactNode[] = [];
  if (c.title)
    lines.push(
      <>
        Renamed from <Q>{c.title.from}</Q> to <Q>{c.title.to}</Q>
      </>,
    );
  if (c.description) lines.push(c.description.to ? "Updated the description" : "Removed the description");
  if (c.status || c.status_name) {
    // Names of the project statuses when the event has them, else the categories.
    const from = c.status_name?.from?.name ?? (c.status ? STATUS_LABEL[c.status.from] : undefined);
    const to = c.status_name?.to?.name ?? (c.status ? STATUS_LABEL[c.status.to] : undefined);
    const filed = c.project && !c.project.from && !c.status; // joined a project: only its default status was given
    if (c.status?.to === "done" && !c.status_name) lines.push("Marked as done");
    else if (c.resumed && to) lines.push(<>Resume date reached: back to {to}</>);
    else if (!filed && from && to)
      lines.push(
        <>
          Status: {from} → {to}
        </>,
      );
  }
  if (c.resume_on)
    lines.push(
      <>
        Resume on: {dayOrNone(c.resume_on.from)} → {dayOrNone(c.resume_on.to)}
      </>,
    );
  if (c.priority)
    lines.push(
      <>
        Priority: {PRIORITY_LABEL[c.priority.from]} → {PRIORITY_LABEL[c.priority.to]}
      </>,
    );
  if (c.due)
    lines.push(
      <>
        Due date: {dayOrNone(c.due.from)} → {dayOrNone(c.due.to)}
      </>,
    );
  if (c.due_time)
    lines.push(
      <>
        Due time: {timeOrNone(c.due_time.from)} → {timeOrNone(c.due_time.to)}
      </>,
    );
  if (c.start_date)
    lines.push(
      <>
        Start date: {dayOrNone(c.start_date.from)} → {dayOrNone(c.start_date.to)}
      </>,
    );
  if (c.start_time)
    lines.push(
      <>
        Start time: {timeOrNone(c.start_time.from)} → {timeOrNone(c.start_time.to)}
      </>,
    );
  if (c.tags)
    lines.push(
      <>
        Tags: {tagsOrNone(c.tags.from)} → {tagsOrNone(c.tags.to)}
      </>,
    );
  if (c.assignee)
    lines.push(
      c.assignee.to ? (
        <>
          Assigned to <Q>{c.assignee.to.name}</Q>
        </>
      ) : (
        <>
          Unassigned
          {c.assignee.from && (
            <>
              {" "}
              (was <Q>{c.assignee.from.name}</Q>)
            </>
          )}
        </>
      ),
    );
  if (c.project) {
    lines.push(
      c.project.to ? (
        <>
          Moved to project <Q>{c.project.to.name}</Q>
        </>
      ) : (
        <>
          Moved to Home
          {c.project.from && (
            <>
              {" "}
              (from <Q>{c.project.from.name}</Q>)
            </>
          )}
        </>
      ),
    );
  }
  return lines;
}

/** What an event of a task was, as the timelines read it. */
export function describe(event: TaskEvent, mention?: MentionOf, agent?: AgentOf, files?: ShownFiles): DescribedEvent {
  const text = (written: string, byAgent: boolean) => (
    <Markdown
      text={written}
      mention={mention && byAgent ? (id) => mention(id, event.task_id) : mention}
      agent={agent}
      file={files?.show}
      byAgent={byAgent}
    />
  );
  switch (event.type) {
    case "created":
      return { icon: "plus", lines: ["Created the task"] };
    case "updated":
      return { icon: "edit", lines: describeChanges(event.changes) };
    case "trashed":
      return {
        icon: "trash",
        lines: [
          event.changes.reason === "project_deleted" && event.changes.project ? (
            <>
              Moved to the trash with project <Q>{event.changes.project.name}</Q>
            </>
          ) : (
            "Moved to the trash"
          ),
        ],
      };
    case "restored":
      return { icon: "rotate", lines: ["Restored from the trash"] };
    case "dependency_added":
      return {
        icon: "lock",
        lines: [
          <>
            Marked as blocked by <Q>{event.changes.task.title ?? `Task #${event.changes.task.id}`}</Q>
          </>,
        ],
      };
    case "dependency_removed":
      return {
        icon: "link",
        lines: [
          <>
            No longer blocked by <Q>{event.changes.task.title ?? `Task #${event.changes.task.id}`}</Q>
          </>,
        ],
      };
    case "attachment_added":
      return {
        icon: "paperclip",
        lines: [
          <>
            Attached {files?.attached(event.changes.filename, event.created_at) ?? <Q>{event.changes.filename}</Q>} (
            {formatBytes(event.changes.size)})
          </>,
        ],
      };
    case "commented":
      return {
        icon: "message",
        lines: ["Commented"],
        body: text(event.changes.body, event.actor?.kind === "agent"),
      };
    case "asked":
      return {
        icon: "message",
        lines: ["Asked a question"],
        body: text(event.changes.question, true),
      };
    case "answered":
      return {
        icon: "check",
        lines: ["Answered"],
        above: (
          <div className="mb-2 border-l-2 border-line pl-3 text-fg-2">
            <Collapsible lines={2}>{text(event.changes.question, true)}</Collapsible>
          </div>
        ),
        body: text(event.changes.answer, event.actor?.kind === "agent"),
      };
    case "attachment_deleted":
      return {
        icon: "paperclip",
        lines: [
          <>
            Removed attachment <Q>{event.changes.filename}</Q>
          </>,
        ],
      };
  }
}
