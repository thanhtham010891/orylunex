import type { Agent } from "./types";

/** The agent that leads a project, whose token its orbit file holds: its project manager, unless disabled. */
export function leadOf(agents: Agent[], project: number): Agent | undefined {
  return agents.find((a) => !a.disabled && a.projects.some((p) => p.project_id === project && p.role === "pm"));
}

/** The fields of the machine, kept in this browser for the next time: never a token. */
export interface MachineFields {
  repository: string;
  base_branch: string;
  check_command: string;
  mcp_url: string;
  /** What installs the packages in a new worktree. */
  setup: string;
  /** Where Claude Code keeps its settings and login on the machine; empty: its own place. */
  claude_config_dir: string;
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
  claude_config_dir: "",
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
    claude_config_dir: read(own, "claude_config_dir"),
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
