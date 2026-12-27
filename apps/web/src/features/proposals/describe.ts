/** The words of a proposal and of what it would change. */
import { formatDay } from "../../shared/lib/format";
import type { Change, Proposal } from "./types";

/** By the agents' tool that was called. */
const ACTS: Record<string, string> = {
  create_plan: "a plan",
  create_tasks: "new tasks",
  update_tasks: "a change of tasks",
  trash_tasks: "to move tasks to the trash",
  link_tasks: "a change of what waits for what",
};

/** "lead-bot proposes a plan". A closing that waits for the merge of its code is agreed already. */
export function proposes({ proposer, tool, state, tasks }: Proposal): string {
  if (state === "waits_merge")
    return `${proposer.name} finishes ${tasks.map((t) => `#${t.id}`).join(", ") || "a task"}`;
  return `${proposer.name} proposes ${ACTS[tool] ?? "a change"}`;
}

const FIELDS: Record<string, string> = {
  start_date: "Start date",
  start_time: "Start time",
  due: "Due date",
  due_time: "Due time",
  resume_on: "Resumes on",
};
const DAYS = new Set(["start_date", "due", "resume_on"]);

/** A field's name as the forms write it. */
export const fieldLabel = (name: string) => FIELDS[name] ?? `${name.charAt(0).toUpperCase()}${name.slice(1)}`;

export function fieldValue(name: string, value: string | null): string {
  if (!value) return "None";
  if (DAYS.has(name)) return formatDay(value);
  return name === "priority" ? fieldLabel(value) : value;
}

/** A task of a proposal: one there is, by its id, or a new one, by its place among those it makes. */
export interface TaskOfProposal {
  task?: number | null;
  new?: number | null;
}
export const taskKey = ({ task, new: place }: TaskOfProposal) => (task ? `#${task}` : `new ${place ?? ""}`);

/** The changes by the task they are about, in the order they are made; those about no task (the team) apart. */
export function byTask(changes: Change[]): { key: string; changes: Change[] }[] {
  const groups = new Map<string, Change[]>();
  for (const change of changes) {
    const key = change.act === "team" ? "team" : taskKey(change);
    groups.set(key, [...(groups.get(key) ?? []), change]);
  }
  return [...groups].map(([key, of]) => ({ key, changes: of }));
}

/** {task: its title}, of every task a proposal names. */
export function titlesOf(proposal: Pick<Proposal, "tasks">, changes: Change[]): Map<string, string> {
  return new Map([
    ...proposal.tasks.map((t) => [taskKey({ task: t.id }), t.title] as const),
    ...changes.filter((c) => c.act !== "team").map((c) => [taskKey(c), c.title] as const),
  ]);
}
