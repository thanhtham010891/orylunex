import type { components } from "../../shared/api/schema";

/** An actor and its work, on the Activity page. */
export type TeamMember = components["schemas"]["TeamMemberOut"];
/** An agent's state on its card; `has_work` matters when it is not seen. */
export type AgentPresence = components["schemas"]["PresenceOut"];
