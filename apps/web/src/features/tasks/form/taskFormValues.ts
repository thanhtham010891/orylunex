import { LIMITS, tooLong } from "../../../shared/api/limits";
import { INVALID_TAG, parseTags } from "../../../shared/lib/format";
import { type ConflictRow, preview } from "../../../shared/ui/ConflictDialog";
import type { Project } from "../../projects";
import { PRIORITY_LABEL, formatDayTime } from "../format";
import type { Priority, Task, TaskInput, TaskType } from "../types";

/* The values, validation and conflict display of the task form. */

/** What the form holds while it is edited: the fields as typed. */
export interface TaskValues {
  type: TaskType;
  title: string;
  description: string;
  priority: Priority;
  start: string;
  startTime: string;
  due: string;
  dueTime: string;
  tagsText: string;
  /** "" for no project. */
  projectId: string;
}

export type Errors = Partial<Record<"title" | "description" | "tags" | "start" | "due", string>>;
/** The fields in the order of the form, to focus the first one with an error. */
export const FIELD_ORDER = ["title", "start", "due", "tags"] as const;

/** The values of a saved task, or of a new one of `type` in the preset project. */
export function taskValues(task: Task | null, type: TaskType, presetProject: number | null = null): TaskValues {
  return {
    type: task?.type ?? type,
    title: task?.title ?? "",
    description: task?.description ?? "",
    priority: task?.priority ?? "medium",
    start: task?.start_date ?? "",
    startTime: task?.start_time ?? "",
    due: task?.due ?? "",
    dueTime: task?.due_time ?? "",
    tagsText: task?.tags.join(", ") ?? "",
    projectId: String(task?.project_id ?? presetProject ?? ""),
  };
}

/** The body to send. The type is sent only when creating: it never changes. */
export function taskInput(values: TaskValues, creating: boolean): TaskInput {
  const milestone = values.type === "milestone";
  return {
    ...(creating ? { type: values.type } : {}),
    title: values.title,
    description: values.description,
    priority: values.priority,
    due: values.due || null,
    tags: parseTags(values.tagsText),
    project_id: values.projectId ? Number(values.projectId) : null,
    start_date: milestone ? null : values.start || null,
    // A time without its date is dropped, like the API does when a date is cleared.
    start_time: !milestone && values.start && values.startTime ? values.startTime : null,
    due_time: values.due && values.dueTime ? values.dueTime : null,
  };
}

export function validate(values: TaskValues): Errors {
  const errors: Errors = {};
  const { start, startTime, due, dueTime } = values;
  const tags = parseTags(values.tagsText);
  if (!values.title.trim()) errors.title = "Title is required.";
  const description = tooLong(values.description, LIMITS.description);
  if (description) errors.description = description;
  if (values.type === "milestone" && !due) errors.due = "A milestone needs a date.";
  if (start && due && start > due) errors.start = "Start date must be on or before the due date.";
  else if (start && start === due && startTime && dueTime && startTime >= dueTime)
    errors.due = "On the same day, the due time must be after the start time.";
  if (tags.length > LIMITS.tags) errors.tags = `At most ${LIMITS.tags} tags.`;
  else if (tags.some((t) => INVALID_TAG.test(t)))
    errors.tags = "Tags cannot contain spaces or '#', nor be only digits.";
  else if (tags.some((t) => t.length > LIMITS.tagLength))
    errors.tags = `Tags can be at most ${LIMITS.tagLength} characters.`;
  return errors;
}

/** Form values that differ from the latest saved task. */
export function conflictRows(mine: TaskInput, theirs: Task, projects: Project[]): ConflictRow[] {
  const projectName = (id: number | null) =>
    id === null ? "No project (Home)" : (projects.find((p) => p.id === id)?.name ?? `Project #${id}`);
  const rows: ConflictRow[] = [];
  const add = (field: string, a: string, b: string) => a !== b && rows.push({ field, mine: a, theirs: b });
  add("Title", mine.title.trim(), theirs.title);
  add("Description", preview(mine.description.trim(), "No description"), preview(theirs.description, "No description"));
  add("Project", projectName(mine.project_id), theirs.project?.name ?? projectName(theirs.project_id));
  add("Priority", PRIORITY_LABEL[mine.priority], PRIORITY_LABEL[theirs.priority]);
  const when = (day: string | null, time: string | null, none: string) => (day ? formatDayTime(day, time) : none);
  add(
    "Start",
    when(mine.start_date, mine.start_time, "No start date"),
    when(theirs.start_date, theirs.start_time, "No start date"),
  );
  add("Due", when(mine.due, mine.due_time, "No due date"), when(theirs.due, theirs.due_time, "No due date"));
  add("Tags", mine.tags.join(", ") || "No tags", theirs.tags.join(", ") || "No tags");
  return rows;
}
