import type { components } from "../../shared/api/schema";

type Schemas = components["schemas"];

/** A decision of a project's PM that waits: `waits_for` says for whom. */
export type Proposal = Schemas["ProposalOut"];
/** Told of one that was approved here, and done. */
export type OnApplied = (proposal: Proposal) => void;
/** With what it would change if it were approved now. */
export type ProposalDetail = Schemas["ProposalDetailOut"];
export type Change = Schemas["ChangeOut"];
export type PlanOutcome = Schemas["PlanOutcomeOut"];
/** What a proposal's reader is told of its project: whether its agents are paused, and which statuses finish a task. */
export interface ProjectOfProposals {
  agents_paused_at: string | null;
  statuses: { name: string; category: string }[];
}
