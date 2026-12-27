import type { components } from "../../shared/api/schema";

type Schemas = components["schemas"];

/** An agent of Settings → Agents: its id, its projects with its role in each, whether it is disabled. */
export type Agent = Schemas["AgentOut"];
/** An agent with its new token, shown once, and the settings of an MCP client that connects as it. */
export type AgentWithToken = Schemas["AgentWithToken"];
/** New memberships, with the version of the agent they were chosen on (a stale one is refused with 409). */
export type AgentAccess = Schemas["AgentAccessUpdate"];
export type AgentCreate = Schemas["AgentCreate"];
export type Role = Schemas["Role"];
/** What the server knows of the agents' MCP server: its address, when `serve` was given ORYLUNEX_MCP_URL. */
export type AgentSettings = Schemas["AgentSettings"];
/** The orbit file `orylunex orbit` reads: the machine, and the lead with its model. It always holds a new token. */
export type OrbitFileRequest = Schemas["OrbitFileRequest"];
export type OrbitFile = Schemas["OrbitFile"];
/** A project's PM, its teammates and what an admin allows it. */
export type Team = Schemas["TeamOut"];
export type Teammate = Schemas["TeammateOut"];
export type TeamLimits = Schemas["TeamLimitsIn"];
export type Model = TeamLimits["models"][number];
export type LeadModel = Schemas["LeadChoice"]["model"];

/** What each role may do, in the order of the choices. */
export const ROLES: { value: Role; label: string; does: string }[] = [
  { value: "pm", label: "Project manager", does: "Every tool: plans, moves dates, trashes tasks" },
  { value: "developer", label: "Developer", does: "Works on its tasks: changes, comments, asks" },
  { value: "tester", label: "Tester", does: "Works on its tasks: changes, comments, asks" },
  { value: "viewer", label: "Viewer", does: "Reads only" },
];

export const roleLabel = (role: Role) => ROLES.find((r) => r.value === role)?.label ?? role;

/** A project an agent can be a member of: what the page passes in. */
export interface ProjectChoice {
  id: number;
  name: string;
  /** How agents name it (SHP); Start orbit names the lead's other projects by it. */
  code?: string;
}
