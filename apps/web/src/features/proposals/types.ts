import type { components } from "../../shared/api/schema";

type Schemas = components["schemas"];

/** A decision of a project's PM that waits: `waits_for` says for whom. */
export type Proposal = Schemas["ProposalOut"];
/** With what it would change if it were approved now. */
export type ProposalDetail = Schemas["ProposalDetailOut"];
export type Change = Schemas["ChangeOut"];
export type PlanOutcome = Schemas["PlanOutcomeOut"];
