import { daysUntil, formatDay, parseDay } from "../../shared/lib/format";
import type { Priority, Task, TaskStatus, TaskType } from "./types";

export const PRIORITY_LABEL: Record<Priority, string> = { low: "Low", medium: "Medium", high: "High" };
export const STATUS_LABEL: Record<TaskStatus, string> = {
  open: "Open",
  in_progress: "In progress",
  pending: "Pending",
  done: "Done",
  missed: "Missed",
  skipped: "Skipped",
};

/** Statuses a user can pick, per type, in workflow order (`missed` is set by the scheduler only). */
export const USER_STATUSES: Record<TaskType, TaskStatus[]> = {
  normal: ["open", "in_progress", "pending", "done"],
  milestone: ["open", "done"],
  schedule: ["open", "in_progress", "done", "skipped"],
};

export const TYPE_LABEL: Record<TaskType, string> = {
  normal: "Task",
  schedule: "Scheduled run",
  milestone: "Milestone",
};

export const isDone = (task: Pick<Task, "status">) => task.status === "done";
export const isMilestone = (task: Pick<Task, "type">) => task.type === "milestone";
/** A run of a schedule: created by its schedule, which owns its dates. */
export const isRun = (task: Pick<Task, "type">) => task.type === "schedule";

/** Blocking tasks that are finished, out of all of them: how close a milestone is. */
export function blockerProgress(task: Pick<Task, "blocked_by">): { done: number; total: number } {
  return { done: task.blocked_by.total - task.blocked_by.open, total: task.blocked_by.total };
}
/** The name to show for a task's status: its project status, or the label of its category. */
export const statusLabel = (task: Pick<Task, "status" | "status_info">) =>
  task.status_info?.name ?? STATUS_LABEL[task.status];

/** "until Dec 20": when a pending task returns by itself to the status it left. */
export const untilLabel = (resumeOn: string) =>
  `until ${parseDay(resumeOn).toLocaleDateString(undefined, { month: "short", day: "numeric" })}`;

/** The status label with the resume date of a pending task: "On hold · until Dec 20". */
export const statusText = (task: Pick<Task, "status" | "status_info"> & { resume_on?: string | null }) =>
  task.status === "pending" && task.resume_on
    ? `${statusLabel(task)} · ${untilLabel(task.resume_on)}`
    : statusLabel(task);

/** Not finished yet: open, in progress or pending. */
export const isOpen = (task: Pick<Task, "status">) =>
  task.status === "open" || task.status === "in_progress" || task.status === "pending";

/** "Dec 15, 2026" or "Dec 15, 2026, 09:00" for a date and its optional time of day. */
export function formatDayTime(day: string, time: string | null | undefined): string {
  return time ? `${formatDay(day)}, ${time}` : formatDay(day);
}

// Lists to tick are task lists in the description: `- [ ] step`, `- [x] step`.
// A line of one: quote marks, a list marker, the box, then some text (GFM needs text after the box).
const TASK_ITEM = /^(?:[ \t]*>)*[ \t]*(?:[-*+]|\d{1,9}[.)])[ \t]+\[([ xX])\][ \t]+\S/;
const FENCE = /^(?:[ \t]*>)*[ \t]*(`{3,}|~{3,})/;

/** Ticked and total task-list items of a description, counted line by line (lists in code blocks are not). */
export function taskListProgress(markdown: string): { done: number; total: number } {
  let done = 0;
  let total = 0;
  let fence = "";
  for (const line of markdown.split("\n")) {
    const mark = FENCE.exec(line)?.[1];
    if (fence) {
      if (mark && mark[0] === fence[0] && mark.length >= fence.length) fence = "";
    } else if (mark) {
      fence = mark;
    } else {
      const box = TASK_ITEM.exec(line)?.[1];
      if (box) {
        total += 1;
        if (box !== " ") done += 1;
      }
    }
  }
  return { done, total };
}

export type DueTone = "overdue" | "soon" | "normal";

export function dueLabel(
  task: Pick<Task, "due" | "status" | "overdue"> & { due_time?: string | null },
): { text: string; tone: DueTone } | null {
  if (!task.due) return null;
  const at = task.due_time ? ` ${task.due_time}` : "";
  if (task.overdue) return { text: `Overdue · ${formatDayTime(task.due, task.due_time)}`, tone: "overdue" };
  const days = daysUntil(task.due);
  if (isOpen(task) && days === 0) return { text: `Due today${at}`, tone: "soon" };
  if (isOpen(task) && days === 1) return { text: `Due tomorrow${at}`, tone: "soon" };
  return { text: formatDayTime(task.due, task.due_time), tone: "normal" };
}

const PREVIEW_LENGTH = 500;

/**
 * A description as one line of plain text, for the preview under a task's title: the markdown marks that would show
 * as symbols (emphasis, code, links, headings, quotes, list bullets, table borders, HTML tags) are left out, the words
 * stay. Only the start is read: the row shows a single line, and a few of these patterns slow down on long text.
 */
export function plainPreview(markdown: string): string {
  return markdown
    .slice(0, PREVIEW_LENGTH)
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1") // links and images: their text
    .replace(/<[^>]*>|^[ \t]*(?:\|?[ \t:|-]*-[ \t:|-]*|`{3,}.*)$/gm, "") // HTML tags, table rules, code fences
    .replace(/^\s*\||\|\s*$|\s\|(?=\s)/gm, " ") // table borders
    .replace(/^\s{0,3}(?:#{1,6}\s+|>\s?|[-*+]\s+(?:\[[ xX]\]\s+)?|\d+[.)]\s+)/gm, "") // line starts
    .replace(/(\*\*|__|~~)(.+?)\1/g, "$2")
    .replace(/(^|[^\w*])[*_]([^*_\s](?:[^*_]*[^*_\s])?)[*_](?=[^\w*]|$)/g, "$1$2")
    .replace(/`+([^`]*)`+/g, "$1")
    .replace(/\s+/g, " ")
    .trim();
}
