import { LIMITS, tooLong } from "../../shared/api/limits";
import { INVALID_TAG, parseTags } from "../../shared/lib/format";
import { type ConflictRow, preview } from "../../shared/ui/ConflictDialog";
import { type Priority, PRIORITY_LABEL } from "../tasks";
import { defaultRule, describeRule } from "./describe";
import { ruleError } from "./rule/ruleError";
import type { Rule, Schedule, ScheduleInput } from "./types";

/* The values, validation and conflict display of the schedule form. */

export interface ScheduleValues {
  title: string;
  description: string;
  priority: Priority;
  tagsText: string;
  /** "" for no project. */
  projectId: string;
  rule: Rule;
}

export type ScheduleErrors = Partial<Record<"title" | "description" | "tags" | "rule", string>>;

/** The values of a saved schedule, or of a new one in the preset project. */
export const scheduleValues = (schedule: Schedule | null, presetProject: number | null = null): ScheduleValues => ({
  title: schedule?.title ?? "",
  description: schedule?.description ?? "",
  priority: schedule?.priority ?? "medium",
  tagsText: schedule?.tags.join(", ") ?? "",
  projectId: String(schedule?.project_id ?? presetProject ?? ""),
  rule: schedule?.rule ?? defaultRule(),
});

export const scheduleInput = (values: ScheduleValues): ScheduleInput => ({
  title: values.title,
  description: values.description,
  priority: values.priority,
  tags: parseTags(values.tagsText),
  project_id: values.projectId ? Number(values.projectId) : null,
  rule: values.rule,
});

export function validateSchedule(values: ScheduleValues): ScheduleErrors {
  const errors: ScheduleErrors = {};
  const { title, tags, rule } = scheduleInput(values);
  if (!title.trim()) errors.title = "Title is required.";
  const description = tooLong(values.description, LIMITS.description);
  if (description) errors.description = description;
  if (tags.length > LIMITS.tags) errors.tags = `At most ${LIMITS.tags} tags.`;
  else if (tags.some((t) => t.length > LIMITS.tagLength))
    errors.tags = `A tag has at most ${LIMITS.tagLength} characters.`;
  else if (tags.some((t) => INVALID_TAG.test(t)))
    errors.tags = "Tags cannot contain spaces or '#', nor be only digits.";
  const ruleProblem = ruleError(rule);
  if (ruleProblem) errors.rule = ruleProblem;
  return errors;
}

/** Form values that differ from the latest saved schedule. */
export function scheduleConflictRows(values: ScheduleValues, theirs: Schedule): ConflictRow[] {
  const mine = scheduleInput(values);
  const rows: ConflictRow[] = [];
  const add = (field: string, a: string, b: string) => a !== b && rows.push({ field, mine: a, theirs: b });
  add("Title", mine.title.trim(), theirs.title);
  add("Description", preview(mine.description.trim(), "No description"), preview(theirs.description, "No description"));
  add("Priority", PRIORITY_LABEL[mine.priority], PRIORITY_LABEL[theirs.priority]);
  add("Tags", mine.tags.join(", ") || "No tags", theirs.tags.join(", ") || "No tags");
  add("When", describeRule(mine.rule), describeRule(theirs.rule));
  return rows;
}
