import { LIMITS, tooLong } from "../../../shared/api/limits";
import { plural } from "../../../shared/lib/format";
import type { ToastOptions } from "../../../shared/ui/Toast";
import { tasksApi } from "../api";
import { PRIORITY_LABEL } from "../format";
import type { Actor, Priority, TagCount, Task, TaskInput, TaskQuery, TaskType } from "../types";
import { asTag, OVERDUE, PRIORITIES, TYPE_WORD, TYPES } from "./searchQuery";

/*
 * What the search box and the line that adds a task need once one of them has the focus: loaded then, not with the
 * first screen.
 */

const TYPE_LABEL: Record<TaskType, string> = { normal: "Tasks", schedule: "Scheduled runs", milestone: "Milestones" };

export interface Suggestion {
  /** The word it writes, e.g. "#bug". */
  value: string;
  /** What it means, e.g. "4 tasks" or "High priority". */
  detail: string;
}

/**
 * What can complete the word being typed: the tags in use not yet in the search (`present`), most used first; the
 * priorities after "!"; the types and "overdue" after "is:"; you, the `people` (actors' names) and "none" after "@". Nothing
 * for a plain word, or for one already complete.
 */
export function suggestionsFor(
  token: string,
  inUse: TagCount[],
  present: string[],
  people: string[] = [],
): Suggestion[] {
  const lower = token.toLowerCase();
  let all: Suggestion[] = [];
  if (lower.startsWith("#")) {
    all = inUse
      .filter((t) => !present.includes(t.name))
      .map((t) => ({ value: `#${t.name}`, detail: plural(t.tasks, "task") }));
  } else if (lower.startsWith("!")) {
    all = PRIORITIES.map((p) => ({ value: `!${p}`, detail: `${PRIORITY_LABEL[p]} priority` }));
  } else if (lower.startsWith("@")) {
    all = [
      { value: "@me", detail: "Assigned to you" },
      ...people.map((name) => ({ value: `@${name}`, detail: "Assigned to them" })),
      { value: "@none", detail: "Assigned to nobody" },
    ];
  } else if (lower.startsWith("is:") || (lower.length >= 2 && "is:".startsWith(lower))) {
    all = [
      ...TYPES.map((t) => ({ value: `is:${TYPE_WORD[t]}`, detail: TYPE_LABEL[t] })),
      { value: OVERDUE, detail: "Past its due date" },
    ];
  }
  const matching = all.filter((s) => s.value.toLowerCase().startsWith(lower));
  return matching.some((s) => s.value.toLowerCase() === lower) ? [] : matching.slice(0, 8);
}

/** What can complete a word of a new task: as in a search, without what only a search asks for. */
export function suggestionsForNew(token: string, inUse: TagCount[], present: string[], people: string[]) {
  return suggestionsFor(token, inUse, present, people).filter((s) => !s.value.startsWith("is:") && s.value !== "@none");
}

/** The suggestions under a box, whose `aria-controls` is `id`; that of the one chosen is `id-<its place>`. */
export function SuggestionList({
  id,
  offered,
  active,
  onActive,
  onChoose,
}: {
  id: string;
  offered: Suggestion[];
  active: number;
  onActive: (index: number) => void;
  onChoose: (suggestion: Suggestion) => void;
}) {
  return (
    <ul
      id={id}
      role="listbox"
      aria-label="Suggestions"
      hidden={!offered.length}
      className="absolute inset-x-0 top-10 z-20 overflow-hidden rounded-lg border border-line bg-surface py-1 shadow-lg"
    >
      {offered.map((s, i) => (
        <li
          key={s.value}
          id={`${id}-${i}`}
          role="option"
          aria-selected={i === active}
          className="flex cursor-pointer items-center justify-between gap-3 px-3 py-1.5 text-[13px] aria-selected:bg-primary-soft"
          // Keeps the focus in the box, so the suggestion goes where the caret is.
          onMouseDown={(e) => e.preventDefault()}
          tabIndex={-1}
          onMouseEnter={() => onActive(i)}
          onClick={() => onChoose(s)}
          onKeyDown={(e) => e.key === "Enter" && onChoose(s)}
        >
          <span className="font-medium">{s.value}</span>
          <span className="text-xs text-muted">{s.detail}</span>
        </li>
      ))}
    </ul>
  );
}

/**
 * A new task as written on one line: "Fix the login #bug !high @dev-bot". The words that set its tags, its priority or
 * who it is assigned to leave the title; what sets nothing (`#12`, `!urgent`, a name nobody has, `is:milestone`, a
 * second priority) stays in it. `me`: the id of whoever is signed in.
 */
export function parseNewTask(text: string, actors: Actor[], me: number | undefined) {
  const title: string[] = [];
  const tags: string[] = [];
  let priority: Priority | undefined;
  let assignee: Actor | undefined;
  for (const word of text.trim().split(/\s+/)) {
    const lower = word.toLowerCase();
    const tag = word.startsWith("#") ? asTag(word.slice(1)) : undefined;
    const level = PRIORITIES.find((p) => `!${p}` === lower);
    const who = actors.find(
      (a) => !a.disabled && (lower === "@me" ? a.id === me : `@${a.name.toLowerCase()}` === lower),
    );
    if (tag && (tags.includes(tag) || tags.length < LIMITS.tags)) {
      if (!tags.includes(tag)) tags.push(tag);
    } else if (level && !priority) priority = level;
    else if (who && !assignee) assignee = who;
    else title.push(word);
  }
  return { title: title.join(" "), tags, priority: priority ?? "medium", assignee_id: assignee?.id ?? null };
}

/** Whether the filters of a list leave out a task just created: the server says, as it does the filtering. */
async function isHidden(task: Task, { sort: _sort, order: _order, project, ...filters }: TaskQuery): Promise<boolean> {
  if (Object.values(filters).every((f) => f === undefined || f === "all" || (Array.isArray(f) && !f.length)))
    return false;
  // Among the newest, not only the newest: someone else may add one at the same moment.
  const newest = { status: "all", ...filters, project, sort: "created_at", order: "desc", limit: 10 } as const;
  try {
    return !(await tasksApi.list(newest)).items.some((t) => t.id === task.id);
  } catch {
    return false;
  }
}

/**
 * Creates the task written on the line and says so, with a way to open it. Returns why it cannot be created as written
 * ("": it was); throws what the server refused.
 */
export async function addWritten(
  text: string,
  line: {
    /** The list the line is in: its project (or Home), and its filters. */
    query: TaskQuery;
    /** Undefined while they load: they are asked for then, so that no name is taken for a word of the title. */
    actors: Actor[] | undefined;
    me: number | undefined;
    create: (data: TaskInput) => Promise<Task>;
    /** What the line holds now: it may go on being written meanwhile. */
    latest: { readonly current: string };
    /** Whether the line waits for the server: until the task is created, not until all is said about it. */
    saving: { current: boolean };
    edit: (text: string) => void;
    toast: (message: string, options: ToastOptions) => void;
    navigate: (to: string) => unknown;
  },
): Promise<string> {
  const written = parseNewTask(text, line.actors ?? (await tasksApi.actors()), line.me);
  if (!written.title) return "Write a title too.";
  const long = tooLong(written.title, LIMITS.title);
  if (long) return long;
  const task = await line.create({
    ...written,
    description: "",
    project_id: typeof line.query.project === "number" ? line.query.project : null,
    due: null,
    due_time: null,
    start_date: null,
    start_time: null,
  });
  line.saving.current = false;
  // Only what was sent leaves the line.
  const now = line.latest.current;
  line.edit(now.startsWith(text) ? now.slice(text.length).trimStart() : now);
  line.toast((await isHidden(task, line.query)) ? "Task created, hidden by the filters" : "Task created", {
    group: "task-created",
    action: { label: "Open", onClick: () => void line.navigate(`/tasks/${task.id}`) },
  });
  return "";
}
