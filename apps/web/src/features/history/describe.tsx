import type { ReactNode } from "react";
import type { ShownFiles } from "../../shared/lib/fileLinks";
import { formatBytes, formatDay } from "../../shared/lib/format";
import { Quoted as Q } from "../../shared/ui/ActivityTimeline";
import { PRIORITY_LABEL, STATUS_LABEL } from "../tasks";
import { Markdown } from "../../shared/ui/Markdown";
import type { AgentOf, MentionOf } from "./describeWithTasks";
import type { TaskChanges, TaskEvent } from "./types";

const dayOrNone = (d: string | null) => (d ? formatDay(d) : "none");
const timeOrNone = (t: string | null) => t ?? "none";
const tagsOrNone = (t: string[]) => (t.length ? t.join(", ") : "none");

/** What an event was: what its maker did, each in words that go on from a name; and for what was said, its text. */
export interface Told {
  lines: ReactNode[];
  /** The question that the text answers. */
  above?: ReactNode;
  body?: ReactNode;
}

/** What was done to each changed field of an `updated` event. */
function describeChanges(c: TaskChanges): ReactNode[] {
  const lines: ReactNode[] = [];
  if (c.title)
    lines.push(
      <>
        renamed it from <Q>{c.title.from}</Q> to <Q>{c.title.to}</Q>
      </>,
    );
  if (c.description) lines.push(c.description.to ? "changed the description" : "removed the description");
  if (c.status || c.status_name) {
    // Names of the project statuses when the event has them, else the categories.
    const from = c.status_name?.from?.name ?? (c.status ? STATUS_LABEL[c.status.from] : undefined);
    const to = c.status_name?.to?.name ?? (c.status ? STATUS_LABEL[c.status.to] : undefined);
    const filed = c.project && !c.project.from && !c.status; // joined a project: only its default status was given
    if (c.status?.to === "done" && !c.status_name) lines.push("marked it as done");
    else if (c.resumed && to) lines.push(<>moved it back to {to}, as its resume date came</>);
    else if (!filed && from && to)
      lines.push(
        <>
          moved it from {from} to {to}
        </>,
      );
  }
  if (c.resume_on)
    lines.push(
      <>
        set the resume date: {dayOrNone(c.resume_on.from)} → {dayOrNone(c.resume_on.to)}
      </>,
    );
  if (c.priority)
    lines.push(
      <>
        changed the priority: {PRIORITY_LABEL[c.priority.from]} → {PRIORITY_LABEL[c.priority.to]}
      </>,
    );
  if (c.due)
    lines.push(
      <>
        changed the due date: {dayOrNone(c.due.from)} → {dayOrNone(c.due.to)}
      </>,
    );
  if (c.due_time)
    lines.push(
      <>
        changed the due time: {timeOrNone(c.due_time.from)} → {timeOrNone(c.due_time.to)}
      </>,
    );
  if (c.start_date)
    lines.push(
      <>
        changed the start date: {dayOrNone(c.start_date.from)} → {dayOrNone(c.start_date.to)}
      </>,
    );
  if (c.start_time)
    lines.push(
      <>
        changed the start time: {timeOrNone(c.start_time.from)} → {timeOrNone(c.start_time.to)}
      </>,
    );
  if (c.tags)
    lines.push(
      <>
        changed the tags: {tagsOrNone(c.tags.from)} → {tagsOrNone(c.tags.to)}
      </>,
    );
  if (c.assignee)
    lines.push(
      c.assignee.to ? (
        <>
          gave it to <b className="font-semibold text-fg">{c.assignee.to.name}</b>
        </>
      ) : (
        <>
          took it from <b className="font-semibold text-fg">{c.assignee.from?.name ?? "whoever had it"}</b>
        </>
      ),
    );
  if (c.project) {
    lines.push(
      c.project.to ? (
        <>
          moved it to project <Q>{c.project.to.name}</Q>
        </>
      ) : (
        <>
          moved it to Home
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
export function describe(event: TaskEvent, mention?: MentionOf, agent?: AgentOf, files?: ShownFiles): Told {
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
      return { lines: ["created the task"] };
    case "updated":
      return { lines: describeChanges(event.changes) };
    case "trashed":
      return {
        lines: [
          event.changes.reason === "project_deleted" && event.changes.project ? (
            <>
              moved it to the trash with project <Q>{event.changes.project.name}</Q>
            </>
          ) : (
            "moved it to the trash"
          ),
        ],
      };
    case "restored":
      return { lines: ["took it out of the trash"] };
    case "dependency_added":
      return {
        lines: [
          <>
            marked it as blocked by <Q>{event.changes.task.title ?? `Task #${event.changes.task.id}`}</Q>
          </>,
        ],
      };
    case "dependency_removed":
      return {
        lines: [
          <>
            said it is no longer blocked by <Q>{event.changes.task.title ?? `Task #${event.changes.task.id}`}</Q>
          </>,
        ],
      };
    case "attachment_added":
      return {
        lines: [
          <>
            attached {files?.attached(event.changes.filename, event.created_at) ?? <Q>{event.changes.filename}</Q>} (
            {formatBytes(event.changes.size)})
          </>,
        ],
      };
    case "commented":
      return {
        lines: ["commented"],
        body: text(event.changes.body, event.actor?.kind === "agent"),
      };
    case "asked":
      return {
        lines: ["asked"],
        body: text(event.changes.question, true),
      };
    case "answered":
      return {
        lines: ["answered"],
        above: text(event.changes.question, true),
        body: text(event.changes.answer, event.actor?.kind === "agent"),
      };
    case "attachment_deleted":
      return {
        lines: [
          <>
            removed the file <Q>{event.changes.filename}</Q>
          </>,
        ],
      };
  }
}
