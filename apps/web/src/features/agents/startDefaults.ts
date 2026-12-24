import type { Agent, AgentChoice, Does, Role } from "./types";

/** The agent's roles in all its projects, `viewer` left out. */
export function workingRoles(agent: Agent): Role[] {
  return [...new Set(agent.projects.map((p) => p.role))].filter((r) => r !== "viewer");
}

/** The agents of a project that can be started: not disabled, with a role there other than `viewer`. */
export function teamOf(agents: Agent[], project: number): Agent[] {
  return agents.filter((a) => !a.disabled && a.projects.some((p) => p.project_id === project && p.role !== "viewer"));
}

/** One agent's choices in the dialog. */
export interface StartChoice {
  checked: boolean;
  model: AgentChoice["model"];
  /** Null until chosen: what its role in the project says. */
  does: Does | null;
}

export function defaultChoice(agent: Agent): StartChoice {
  return { checked: true, model: workingRoles(agent).includes("pm") ? "opus" : "sonnet", does: null };
}

/** What an agent does: its role in the project, and a developer whose specialty says so reviews. */
export function defaultDoes(agent: Agent, project: number): Does {
  const member = agent.projects.find((p) => p.project_id === project);
  if (member?.role === "pm") return "plan";
  if (member?.role === "tester") return "test";
  return /lead|review/i.test(member?.specialty ?? "") ? "review" : "develop";
}

/** What is wrong with a team of these, or "". */
export function teamError(does: Does[]): string {
  if (does.filter((d) => d === "plan").length !== 1) return "A team has one project manager: check exactly one.";
  return does.includes("develop") ? "" : "A team has at least one agent that develops.";
}

/** The fields of the machine, kept in this browser for the next time: never a token. */
export interface MachineFields {
  repository: string;
  base_branch: string;
  check_command: string;
  mcp_url: string;
  /** What installs the packages in a new worktree, and the status of a task to merge. */
  setup: string;
  merge_status: string;
}

const KEY = "orylunex.start-orbit";
type Texts = Record<string, unknown>;
const texts = (value: unknown): Texts => (typeof value === "object" && value !== null ? (value as Texts) : {});

function kept(): Texts {
  try {
    return texts(JSON.parse(localStorage.getItem(KEY) ?? "{}"));
  } catch {
    return {};
  }
}

const EMPTY: MachineFields = {
  repository: "",
  base_branch: "main",
  check_command: "",
  mcp_url: "",
  setup: "",
  merge_status: "Ready to merge",
};

/** The fields kept from the last time for this project; the defaults when there are none, or when the browser blocks
 * storage. The repository and its commands are one project's; the MCP address serves all. */
export function storedMachine(project: number): MachineFields {
  const all = kept();
  const own = texts(texts(all.projects)[project]);
  const read = (from: Texts, name: keyof MachineFields) => {
    const value = from[name];
    return typeof value === "string" ? value : EMPTY[name];
  };
  return {
    repository: read(own, "repository"),
    base_branch: read(own, "base_branch"),
    check_command: read(own, "check_command"),
    mcp_url: read(all, "mcp_url"),
    setup: read(own, "setup"),
    merge_status: read(own, "merge_status"),
  };
}

export function storeMachine(project: number, { mcp_url, ...own }: MachineFields) {
  try {
    const projects = { ...texts(kept().projects), [project]: own };
    localStorage.setItem(KEY, JSON.stringify({ mcp_url, projects }));
  } catch {
    // Storage is blocked: the fields are asked again next time.
  }
}
