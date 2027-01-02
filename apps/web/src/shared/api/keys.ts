import { useQueryClient, type Query, type QueryClient } from "@tanstack/react-query";
import { useCallback } from "react";
import { events } from "./http";

/** Query keys of every feature, in one place so any change can refresh what depends on it. */
export const keys = {
  tasks: (query: object) => ["tasks", query] as const,
  /** A list loaded page by page; its data is not shaped like that of `tasks`. */
  taskPages: (query: object) => ["task-pages", query] as const,
  /** Every list loaded page by page: the prefix of `taskPages`. */
  allTaskPages: ["task-pages"] as const,
  task: (id: number) => ["task", id] as const,
  stats: (project?: number | "none") => ["stats", project ?? "all"] as const,
  projects: ["projects"] as const,
  project: (id: number) => ["project", id] as const,
  /** A project's own history (its description, its agents' pauses), page by page. */
  projectHistory: (id: number) => ["project-history", id] as const,
  /** The project's description before and after one change of it. */
  oldDescription: (id: number, event: number) => ["project-history", id, "description", event] as const,
  /** A task's history; with `part`, only that, "all" of it, or that of a "page" of a wiki (the prefix of all). */
  history: (taskId: number, part?: "story" | "conversation" | "all" | "page") =>
    (part ? ["history", taskId, part] : ["history", taskId]) as readonly unknown[],
  dependencies: (taskId: number) => ["dependencies", taskId] as const,
  /** The tasks a task mentions, and those that mention it. */
  mentions: (taskId: number) => ["mentions", taskId] as const,
  /** The tasks a comment, a question or an answer names, read at once for all those shown. */
  namedTasks: (ids: number[]) => ["named-tasks", ids] as const,
  /** What would move if the tasks that follow a task moved as its due date did. */
  shiftPreview: (taskId: number, from: string, to: string) => ["shift-preview", taskId, from, to] as const,
  /** The languages speech can be turned into text in. */
  speech: ["speech"] as const,
  /** How large a file may be, a setting of the server. */
  attachmentLimits: ["attachment-limits"] as const,
  attachments: (taskId: number) => ["attachments", taskId] as const,
  /** The bytes of one attachment, which never change: not refetched after a change (`useInvalidateAll`). */
  attachmentContent: (taskId: number, id: number, as: "blob" | "text" = "blob") =>
    ["attachment-content", taskId, id, as] as const,
  /** Whether the link a join page opened still works: one link a page, its secret never in a key. */
  joinLink: ["join-link"] as const,
  /** The pages of a project's wiki, asked at every ring: their order has no event. */
  wikiTree: (project: number) => ["wiki", "tree", project] as const,
  wikiSearch: (project: number, words: string) => ["wiki", "search", project, words] as const,
  wikiPage: (id: number) => ["wiki", "page", id] as const,
  /** What one change did to the text of a page. */
  wikiText: (id: number, event: number) => ["wiki", "text", id, event] as const,
  trashedWikiPages: ["trash", "wiki"] as const,
  /** The pages these numbers name, as `namedTasks`. */
  namedPages: (ids: number[]) => ["named-tasks", "pages", ids] as const,
  timeline: (project?: number | "none") => ["timeline", project ?? "all"] as const,
  /** The tasks due in the days a month's calendar shows. */
  calendar: (project: number | "none" | undefined, from: string, to: string) =>
    ["calendar", project ?? "all", from, to] as const,
  trash: ["trash"] as const,
  /** The tasks in the trash, loaded a page at a time; and only their number, for the sidebar. */
  trashPages: ["trash", "pages"] as const,
  trashCount: ["trash", "count"] as const,
  schedules: (query: object) => ["schedules", query] as const,
  /** Only how many schedules are active, for the sidebar. */
  activeScheduleCount: (project?: number | "none") => ["schedule-count", "active", project ?? "all"] as const,
  schedule: (id: number) => ["schedule", id] as const,
  scheduleRuns: (id: number) => ["schedule-runs", id] as const,
  scheduleHistory: (id: number) => ["schedule-history", id] as const,
  scheduleTrash: ["schedule-trash"] as const,
  scheduleTrashPages: ["schedule-trash", "pages"] as const,
  scheduleTrashCount: ["schedule-trash", "count"] as const,
  schedulePreview: (rule: object | null, count: number, scheduleId?: number) =>
    ["schedule-preview", rule, count, scheduleId ?? "new"] as const,
  settings: ["settings"] as const,
  /** How the daily backups go, in Settings. */
  backups: ["backups"] as const,
  /** Who is signed in. */
  session: ["session"] as const,
  /** The invite and reset links that still work, in Settings → People. */
  links: ["links"] as const,
  /** The tags in use, with how many tasks have each. */
  tags: ["tags"] as const,
  /** The questions agents asked the people that wait for an answer; and only their numbers, for the sidebar. */
  questions: ["questions"] as const,
  waitingQuestions: (project?: number | "none") => ["questions", "waiting", project ?? "all"] as const,
  questionCounts: ["questions", "counts"] as const,
  /** What orbit asks the admins about a project. */
  orbitQuestions: (project: number) => ["questions", "orbit", project] as const,
  orbitQuestion: (id: number) => ["questions", "orbit one", id] as const,
  /** One question that left the lists while its answer was being written. */
  question: (id: number) => ["questions", "one", id] as const,
  taskQuestions: (task: number) => ["questions", "task", task] as const,
  /** The decisions of the agents' PMs that wait; and one of them, with what it would change. */
  proposals: ["proposals"] as const,
  waitingProposals: (project: number, person: boolean) =>
    ["proposals", "list", project, person ? "person" : "all"] as const,
  taskProposals: (task: number) => ["proposals", "list", "task", task] as const,
  proposal: (id: number) => ["proposals", "one", id] as const,
  /** The reports a project's PM agent posted, page by page. */
  reports: (project: number) => ["reports", project] as const,
  /** The people and the agents: who a task can be assigned to. */
  actors: ["actors"] as const,
  /** The agents with their ids and roles, in Settings → Agents. */
  agents: ["agents"] as const,
  /** A project's PM, the teammates it made and what an admin allows it, in the project's settings. */
  projectTeam: (project: number) => ["project-team", project] as const,
  /** What a project's orbit does, asked again and again by its page. */
  orbit: (project: number) => ["orbit", project] as const,
  /** The runs whose log is kept; and the lines of one, all or some of them. */
  orbitLog: (project: number, ...lines: (string | number | boolean)[]) => ["orbit-log", project, ...lines] as const,
  /** The configuration of a project's orbit, for admins. */
  orbitConfiguration: (project: number) => ["orbit-configuration", project] as const,
  /** Every actor and its work, on the Activity page. */
  team: (project?: number | "none") => ["team", project ?? "all"] as const,
  /** What the agents of a project leave to the people, or whether one task is of that; with versions. */
  leftToPeople: (project: number, task?: number) => ["left-to-people", project, task ?? "all"] as const,
  /** Each agent's state (working, waiting, not seen), asked at every ring of the server and every 30 seconds by the Activity page. */
  presence: (project?: number) => ["presence", project ?? "all"] as const,
  /** What the sessions of the agents do, asked at every ring of the server and every 30 seconds by the pages that show it. */
  agentSessions: ["agent-sessions"] as const,
  /** The tasks the agents are stuck on, asked as the sessions are. */
  stuckTasks: (project: number | "none" | undefined) => ["agent-sessions", "stuck", project ?? "all"] as const,
  /** The last steps of one session. */
  sessionSteps: (id: string) => ["session-steps", id] as const,
  /** The events of every task, newest first, by who made them and in which project. */
  activity: (filters: object) => ["activity", filters] as const,
  /** The id of the newest event, asked at every ring of the server by every page. */
  latestEvent: ["latest-event"] as const,
};

/**
 * What only shows counts or a record of the past: refetched after a change, but not waited for. Everything else
 * carries versions, or what was just changed, and is back before a mutation is done, so that the next edit sends the
 * latest version.
 */
const IN_BACKGROUND = new Set<string>([
  "backups",
  "session",
  "stats",
  "tags",
  "trash",
  "schedule-trash",
  "schedule-count",
  "history",
  "mentions",
  "named-tasks",
  "schedule-history",
  "project-history",
  "shift-preview",
  "schedule-preview",
  "actors",
  "questions",
  "proposals",
  "reports",
  "team",
  "presence",
  "agent-sessions",
  "session-steps",
  "orbit",
  "activity",
]);

const inBackground = (query: Query) => IN_BACKGROUND.has(String(query.queryKey[0]));
/** What a change does not read again: the bytes of a file, which never change, and the newest event, asked when the
 * server rings or at its own interval. */
const unchanging = (query: Query) =>
  query.queryKey[0] === "attachment-content" || query.queryKey[0] === keys.latestEvent[0];

/** The lists of tasks: what a change is usually made in, and where its result is looked for. */
const isTaskList = (query: Query) => query.queryKey[0] === "task-pages" || query.queryKey[0] === "tasks";

/**
 * Any change can affect lists, counts, the sidebar and the trash: refetch everything that is mounted. The promise
 * waits for all but the counts and records of IN_BACKGROUND. These start last, and the lists of tasks first: a browser
 * sends about six requests at a time to a server, and the others wait for their turn. `leave`: what is not refetched.
 */
export function invalidateAll(client: QueryClient, leave: (query: Query) => boolean = () => false) {
  const lists = client.invalidateQueries({ predicate: isTaskList });
  const others = client.invalidateQueries({
    predicate: (query) => !isTaskList(query) && !inBackground(query) && !unchanging(query) && !leave(query),
  });
  void client.invalidateQueries({ predicate: (query) => inBackground(query) && !leave(query) });
  return Promise.all([lists, others]);
}

/** `invalidateAll`, for the mutations. */
export function useInvalidateAll() {
  const client = useQueryClient();
  // The same function on every render, so an effect can list it as a dependency without running each time.
  return useCallback(() => {
    events.loaded = events.written;
    return invalidateAll(client);
  }, [client]);
}
