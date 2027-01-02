import type { components } from "../../shared/api/schema";

/** The task types of the API, generated from its OpenAPI document (shared/api/schema.d.ts). */
type Schemas = components["schemas"];

export type Priority = Schemas["TaskOut"]["priority"];
/** A tag in use, and how many tasks outside the trash have it. */
export type TagCount = Schemas["TagOut"];
export type TaskType = Schemas["TaskOut"]["type"];
/** The category of the task's status. `missed` and `skipped` only happen to runs of a
 * schedule; a milestone is never `in_progress` or `pending`, a run never `pending`. */
export type TaskStatus = Schemas["TaskOut"]["status"];

/** A status change: a category (the project picks its default status) or one status of the task's project. */
export type StatusChange = { status: TaskStatus } | { status_id: number };

/** The project status a task shows; null in Home and for missed or skipped runs. */
export type StatusInfo = Schemas["StatusInfoOut"];
export type Task = Schemas["TaskOut"];
/** Who a task can be assigned to: a person, or an AI agent. */
export type Actor = Schemas["ActorOut"];
export type TaskSummary = Schemas["TaskSummaryOut"];
/** A task at the other end of a mention. */
export type MentionedTask = Schemas["MentionedTaskOut"];
/** A page of a wiki at the other end of a mention. */
export type MentionedPage = Schemas["MentionedPageOut"];
export type TaskMentions = Schemas["MentionsOut"];
export type Stats = Schemas["StatsOut"];

export interface TaskInput {
  /** Only sent when creating: the type never changes. */
  type?: TaskType;
  title: string;
  description: string;
  priority: Priority;
  due: string | null;
  tags: string[];
  project_id: number | null;
  start_date: string | null;
  start_time: string | null;
  due_time: string | null;
  assignee_id?: number | null;
}

/** What the task page can change in place: the Properties panel, the title and the description. */
export type TaskEdit = Partial<
  Pick<
    TaskInput,
    "title" | "description" | "priority" | "start_date" | "start_time" | "due" | "due_time" | "assignee_id"
  >
>;

/** The same change for several tasks. */
export type BulkChanges = Schemas["BulkChanges"];

/** Where a task goes in the manual order: right before or right after another task, given by its id. */
export type Place = { before: number } | { after: number };

export type Status = "all" | TaskStatus;
export type SortKey =
  "default" | "created_at" | "updated_at" | "completed_at" | "due" | "priority" | "title" | "manual";
export type SortOrder = "asc" | "desc";

export interface TaskQuery {
  /** `unfinished`: Open, In progress or Pending. */
  status?: Status | "unfinished";
  /** Comma-separated task types; omit for all. */
  type?: string;
  q?: string;
  /** Project id, or "none" for Home. Omit for all projects. */
  project?: number | "none";
  /** One status of the project. */
  status_id?: number;
  /** Only the tasks due on or after this day, and on or before `due_to` (YYYY-MM-DD). */
  due_from?: string;
  due_to?: string;
  /** Only the unfinished tasks due before the org's today. */
  overdue?: boolean;
  /** Only the tasks of this actor (its name, any case), or "none" for those assigned to nobody. */
  assignee?: string;
  priority?: Priority;
  /** Only the tasks with every one of these tags. */
  tag?: string[];
  sort?: SortKey;
  order?: SortOrder;
  limit?: number;
  offset?: number;
}

/** A due date that a user changed, from one day to another ("YYYY-MM-DD"): what follows the task may move too. */
export type DueMove = { from: string; to: string };
