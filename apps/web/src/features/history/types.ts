import type { ProjectRef } from "../projects";
import type { Priority, TaskStatus } from "../tasks";

export type FieldChange<T> = { from: T; to: T };

export interface TaskChanges {
  title?: FieldChange<string>;
  /** Its lengths in characters, not its text (0: no description). */
  description?: FieldChange<number>;
  priority?: FieldChange<Priority>;
  due?: FieldChange<string | null>;
  tags?: FieldChange<string[]>;
  status?: FieldChange<TaskStatus>;
  start_date?: FieldChange<string | null>;
  /** "HH:MM" or null (the whole day). */
  start_time?: FieldChange<string | null>;
  due_time?: FieldChange<string | null>;
  project?: FieldChange<ProjectRef | null>;
  /** The project status, by its name at the time of the change. */
  status_name?: FieldChange<{ id: number; name: string } | null>;
  /** The day a pending task returns by itself to the status it left. */
  resume_on?: FieldChange<string | null>;
  /** Set when the task returned by itself on its resume date. */
  resumed?: true;
  assignee?: FieldChange<ActorRef | null>;
}

/** A person or an agent, by its name at the time. */
export interface ActorRef {
  id: number;
  name: string;
  kind: "human" | "agent";
}

/** `actor`: who made it; null for the scheduler (`via`), or an assistant that did not name itself. */
export type TaskEvent = {
  id: number;
  task_id: number;
  created_at: string;
  via: "assistant" | "scheduler" | null;
  actor: ActorRef | null;
} & (
  | { type: "created"; changes: { title: string } }
  | { type: "updated"; changes: TaskChanges }
  | { type: "trashed"; changes: { reason?: "project_deleted"; project?: ProjectRef } }
  | { type: "restored"; changes: Record<string, never> }
  | { type: "dependency_added" | "dependency_removed"; changes: { task: { id: number; title: string | null } } }
  | { type: "attachment_added" | "attachment_deleted"; changes: { filename: string; size: number } }
  | { type: "commented"; changes: { body: string; /** An agent's, for its own next session. */ note?: true } }
  | { type: "asked"; changes: { question_id: number; question: string } }
  | { type: "answered"; changes: { question_id: number; question: string; answer: string } }
);

/** An event of the activity of every task, with the task it is about. */
export type ActivityEvent = TaskEvent & { task: { id: number; title: string } };

/** The kinds of event the activity can be narrowed to: the conversation, the changes of status, of assignee. */
export const ACTIVITY_KINDS = ["comments", "status", "assigned"] as const;
export type ActivityKind = (typeof ACTIVITY_KINDS)[number];

/** Which events the activity of every task shows: those of one actor, of one project's tasks, of one kind. */
export interface ActivityFilters {
  actor?: number;
  /** A project's id, or "none" for Home. */
  project?: number | "none";
  kind?: ActivityKind;
}

/** The story of a task: what was said, and who had it and how far it was; or all of its history, each edit too. Of a page, only
 * what was said: its other events have a shape of their own. */
export type HistoryPart = "story" | "conversation" | "all";

/** Where on the task page an event shows: its conversation, its files, or its activity (the hash of the link). */
export function taskAnchor(type: string): "comments" | "attachments" | "activity" {
  if (type === "commented" || type === "asked" || type === "answered") return "comments";
  if (type === "attachment_added" || type === "attachment_deleted") return "attachments";
  return "activity";
}

/** Whether an event is something said: a comment, a question or an answer. */
export const isSaid = ({ type }: TaskEvent): boolean => type === "commented" || type === "asked" || type === "answered";
/** Whether it is what an agent wrote for its own next session. */
export const isNote = (event: TaskEvent): boolean => event.type === "commented" && !!event.changes.note;
