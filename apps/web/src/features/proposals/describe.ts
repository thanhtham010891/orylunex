/** The words of a proposal and of what it would change. */
import { formatDay, plural } from "../../shared/lib/format";
import { visible } from "../../shared/lib/allShown";
import { headline } from "../../shared/lib/headline";
import type { Change, Proposal, ProjectOfProposals } from "./types";

/** By the agents' tool that was called. */
const ACTS: Record<string, string> = {
  create_plan: "a plan",
  create_tasks: "new tasks",
  update_tasks: "a change of tasks",
  trash_tasks: "to move tasks to the trash",
  link_tasks: "a change of what waits for what",
  shift_followers: "to move the tasks that follow",
  set_brief: "another description of the project",
  write_page: "a change of a wiki page",
  trash_page: "to move a wiki page to the trash",
};

export const waits = ({ state }: Pick<Proposal, "state">) => state.startsWith("waits_");

/** "lead-bot proposes a plan". A closing that waits for the merge of its code is agreed already. */
export function proposes({ proposer, tool, state, tasks }: Proposal): string {
  if (state === "waits_merge")
    return `${proposer.name} finishes ${tasks.map((t) => `#${t.id}`).join(", ") || "a task"}`;
  return `${proposer.name} proposes ${ACTS[tool] ?? "a change"}`;
}

/** The tasks or pages of the wiki it is about, which tell it from the others: ": #14 Beta and 2 more". Not those a plan
 * only starts from, nor where a page would go, nor on the page of the task. */
export function about({ tool, state, tasks, pages }: Proposal, page?: number): string {
  const [first, ...more] = tool === "write_page" ? pages.slice(0, 1) : [...tasks, ...pages];
  if (first?.id === page && tool === "trash_page" && more.length)
    return ` with the ${plural(more.length, "page")} inside it`;
  if (!first || first.id === page || state === "waits_merge" || tool === "create_plan" || tool === "create_tasks")
    return "";
  return `: #${first.id} ${visible(first.title)}${more.length ? ` and ${more.length} more` : ""}`;
}

/** What one is called in a list, and above it: the first line of its reasons when that is a title, and what is left of
 * them to read below. */
export function titled(proposal: Proposal): { title: string; rest: string } {
  const own = headline(proposal.why);
  if (own) return { ...own, title: visible(own.title) };
  const named = [...proposal.tasks, ...proposal.pages];
  const { title } = named[0] ?? {};
  const short = named.length === 1 && title ? visible(title) : `${proposes(proposal)}${about(proposal)}`;
  return { title: short, rest: proposal.why };
}

/** Whether it finishes a milestone. */
export const ofMilestone = ({ milestones }: Pick<Proposal, "milestones">) => milestones.length > 0;

/** "pm asks you to approve a milestone: #9 Payments": always with its number, as its PM may call it anything. */
export function asksFor({ proposer, milestones, tasks }: Proposal): string {
  const named = milestones.map((id) => `#${id} ${visible(tasks.find((t) => t.id === id)?.title ?? "")}`.trim());
  const what = named.length === 1 ? "a milestone" : plural(named.length, "milestone");
  return `${proposer.name} asks you to approve ${what}: ${named.join(", ")}`;
}

/** What nobody ran or looked at of the work it finishes, as its PM says, in markdown; else nothing. */
export const notTried = ({ not_tried }: Pick<Proposal, "not_tried">) => (not_tried ?? "").trim();

/** What became of one that no longer waits. */
export function outcome({ state, decided_by, reason }: Proposal): string {
  const by = decided_by ? ` by ${decided_by.name}` : "";
  switch (state) {
    case "applied":
      return by ? `Approved${by}` : "Done: its code is merged";
    case "sent_back":
      return `Sent back${by}`;
    case "void":
      return `Nothing was changed. ${reason}`;
    case "replaced":
      return "Replaced by a newer proposal";
    case "objected":
    case "waits_pm":
    case "waits_person":
    case "waits_merge":
      return "It no longer waits";
  }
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
  return name === "priority" ? fieldLabel(value) : visible(value);
}

/** A page of the wiki says it in other words than a task. */
export const pageFieldLabel = (name: string) =>
  name === "below" ? "Inside" : name === "before" ? "Right before" : fieldLabel(name);
export const pageFieldValue = (name: string, value: string | null) =>
  name === "below" && !value ? "the top of the wiki" : fieldValue(name, value);

/** A task or a page of a proposal: one there is, by its id, or a new one, by its place among those it makes. */
export interface TaskOfProposal {
  task?: number | null;
  page?: number | null;
  new?: number | null;
}
export const taskKey = ({ task, page, new: place }: TaskOfProposal) =>
  (task ?? page) ? `#${task ?? page}` : `new ${place ?? ""}`;

/** The changes of one task. */
interface Group {
  key: string;
  changes: Change[];
}

/** Whether these changes are of the project itself, not of a task. */
export const ofProject = ({ key }: Pick<Group, "key">) => key === "team" || key === "brief";

/** The changes by the task they are about, the milestones first, else in the order they are made; those of the project
 * itself (its team, its description) apart. */
export function byTask(changes: Change[]): Group[] {
  const groups = new Map<string, Change[]>();
  for (const change of changes) {
    const key = ofProject({ key: change.act }) ? change.act : taskKey(change);
    groups.set(key, [...(groups.get(key) ?? []), change]);
  }
  const milestone = ({ changes: [first] }: Group) => Number(!!first?.milestone);
  return [...groups].map(([key, of]) => ({ key, changes: of })).sort((a, b) => milestone(b) - milestone(a));
}

/** "12 new tasks, 1 new milestone, 2 changed": how much a proposal of several tasks comes to; else nothing. */
export function counts(groups: Group[]): string {
  const about = groups.filter((g) => !ofProject(g));
  if (about.length < 2) return "";
  const kinds = about.map(({ changes }) => {
    if (changes.some((c) => c.act === "trash" || c.act === "trash_page")) return "trash";
    if (!changes.some((c) => c.act === "make")) return "changed";
    return changes[0]?.milestone ? "milestone" : "task";
  });
  const count = (kind: (typeof kinds)[number]) => kinds.filter((k) => k === kind).length;
  const [tasks, milestones, changed, trashed] = [count("task"), count("milestone"), count("changed"), count("trash")];
  return [
    tasks && plural(tasks, "new task"),
    milestones && plural(milestones, "new milestone"),
    changed && `${changed} changed`,
    trashed && `${trashed} to the trash`,
  ]
    .filter(Boolean)
    .join(", ");
}

/** Whether these changes of a task finish it. A status is known by its name here, or by its category. */
export function finishes(changes: Change[], project?: ProjectOfProposals): boolean {
  const done = (name: string | null) =>
    name === "done" || !!project?.statuses.some((s) => s.name === name && s.category === "done");
  return changes.some((c) => c.fields.some((f) => f.name === "status" && done(f.after) && !done(f.before)));
}

/** {task: its title}, of every task a proposal names. */
export function titlesOf(proposal: Pick<Proposal, "tasks">, changes: Change[]): Map<string, string> {
  return new Map([
    ...proposal.tasks.map((t) => [taskKey({ task: t.id }), visible(t.title)] as const),
    ...changes.filter((c) => !ofProject({ key: c.act })).map((c) => [taskKey(c), visible(c.title)] as const),
  ]);
}
