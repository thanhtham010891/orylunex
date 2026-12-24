import { CATEGORIES, type ProjectColor, type ProjectStatus, type StatusCategory } from "../../projects";
import { STATUS_LABEL, USER_STATUSES, isMilestone, isOpen } from "../format";
import type { Place, Task, TaskQuery } from "../types";

/** One column of the board: a category (all tasks, Home) or one status of the project. */
export interface Column {
  key: string;
  label: string;
  category: StatusCategory;
  /** The project status of the column; null for a category column. */
  statusId: number | null;
  color: ProjectColor | null;
  /** First column of its category among project statuses: it carries the category caption. */
  firstOfCategory: boolean;
}

/** A card dropped in the column `to`, until the server's answer is on screen. */
export interface Move {
  task: Task;
  to: string;
  /** Its place in the manual order; without one it is shown first. */
  place?: Place;
}

/** Done tasks pile up: the board shows the most recently finished ones only. */
export const DONE_LIMIT = 30;

export const DRAG_TYPE = "application/x-orylunex-task";

export const EMPTY: Record<StatusCategory, string> = {
  open: "No open tasks.",
  in_progress: "Drag a task here when work starts.",
  pending: "Drag a task here while it waits.",
  done: "Nothing done yet.",
};

export function columnsOf(statuses: ProjectStatus[] | undefined): Column[] {
  if (!statuses?.length) {
    return CATEGORIES.map((c) => ({
      key: c,
      label: STATUS_LABEL[c],
      category: c,
      statusId: null,
      color: null,
      firstOfCategory: true,
    }));
  }
  return statuses.map((s, i) => ({
    key: `s${s.id}`,
    label: s.name,
    category: s.category,
    statusId: s.id,
    color: s.color,
    firstOfCategory: statuses[i - 1]?.category !== s.category,
  }));
}

/** The column a task is in: its project status (the category's default when it has none), or its category. */
export function inColumn(task: Task, column: Column): boolean {
  return column.statusId === null ? task.status === column.category : task.status_info?.id === column.statusId;
}

/** Why `task` cannot be dropped in `column`, or null when it can. */
export function refusal(task: Task, column: Column): string | null {
  if (inColumn(task, column)) return null;
  if (!USER_STATUSES[task.type].includes(column.category)) {
    return `${isMilestone(task) ? "A milestone" : "A run of a schedule"} is never ${STATUS_LABEL[column.category].toLowerCase()}`;
  }
  if (column.category === "done" && isOpen(task) && task.blocked_by.open > 0)
    return "Blocked: finish its blocking tasks first";
  return null;
}

/** The tasks of one column: the filter's, with the column's status. Done: the most recently finished first. */
export function columnQuery(filter: TaskQuery, column: Column): TaskQuery {
  return {
    ...filter,
    ...(column.category === "done" && { sort: "completed_at", order: "desc" }),
    ...(column.statusId === null ? { status: column.category } : { status_id: column.statusId }),
  };
}

/** Where a card dropped at `index` of `cards` goes, or null when that is where it already is, or nothing is there. */
export function placeAt(cards: Task[], index: number, task: Task): Place | null {
  const [above, below] = [cards[index - 1], cards[index]];
  if (above?.id === task.id || below?.id === task.id) return null;
  if (below) return { before: below.id };
  return above ? { after: above.id } : null;
}

/** `cards` with `moved` at its place; first when it has none or its neighbor is not shown. */
function insert(cards: Task[], moved: Task, place: Place | undefined): Task[] {
  if (!place) return [moved, ...cards];
  const after = "after" in place;
  const neighbor = cards.findIndex((t) => t.id === (after ? place.after : place.before));
  const at = neighbor < 0 ? 0 : neighbor + (after ? 1 : 0);
  return [...cards.slice(0, at), moved, ...cards.slice(at)];
}

/** The cards of a column and their number while a card is on its way: it is shown where it was dropped. */
export function withMove(column: Column, tasks: Task[], total: number, move: Move | null) {
  if (!move) return { cards: tasks, count: total };
  const here = tasks.some((t) => t.id === move.task.id);
  const rest = tasks.filter((t) => t.id !== move.task.id);
  if (move.to !== column.key) return { cards: rest, count: here ? total - 1 : total };
  const moved: Task = {
    ...move.task,
    status: column.category,
    status_info:
      column.statusId === null || column.color === null
        ? null
        : { id: column.statusId, name: column.label, color: column.color, category: column.category },
  };
  return { cards: insert(rest, moved, move.place), count: here ? total : total + 1 };
}
