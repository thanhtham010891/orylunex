/** Test data of proposals (used by tests only). */
import type { Change, Proposal, ProposalDetail } from "./types";

export const LEAD = { id: 9, name: "lead-bot", kind: "agent" } as const;
export const ALICE = { id: 1, name: "alice", kind: "human" } as const;

export const makeProposal = (fields: Partial<Proposal> = {}): Proposal => ({
  id: 1,
  project_id: 3,
  proposer: LEAD,
  tool: "create_plan",
  why: "The site needs **search**",
  not_tried: null,
  state: "waits_person",
  waits_for: "a person",
  tasks: [],
  pages: [],
  milestones: [],
  created_at: "2026-12-20T09:00:00+00:00",
  decided_by: null,
  decided_at: null,
  reason: "",
  ...fields,
});
export const makeChange = (fields: Partial<Change>): Change => ({
  act: "change",
  task: null,
  page: null,
  new: null,
  title: "",
  milestone: false,
  fields: [],
  blocked_by: null,
  blocked_by_new: null,
  ...fields,
});
export const makeDetail = (of: Proposal, fields: Partial<ProposalDetail> = {}): ProposalDetail => ({
  ...of,
  changes: [],
  plan: null,
  texts: [],
  problem: null,
  earlier: [],
  ...fields,
});
