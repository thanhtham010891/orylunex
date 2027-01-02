import { queryOptions, useMutation, useQuery } from "@tanstack/react-query";
import { json, qs, send } from "../../shared/api/http";
import { keys, useInvalidateAll } from "../../shared/api/keys";
import { waits } from "./describe";
import type { Proposal, ProposalDetail } from "./types";

export const proposalsApi = {
  /** Those of a project that wait, the oldest first. `person`: only those that wait for a person. */
  waiting: (project: number, person: boolean, signal?: AbortSignal) =>
    json<Proposal[]>(`/api/proposals${qs({ project, person: person ? "true" : undefined })}`, { signal }),
  ofTask: (task: number, signal?: AbortSignal) => json<Proposal[]>(`/api/proposals${qs({ task })}`, { signal }),
  one: (id: number, signal?: AbortSignal) => json<ProposalDetail>(`/api/proposals/${id}`, { signal }),
  /** `note`: what its proposer reads with the approval, if anything. */
  approve: (id: number, note?: string) =>
    json<Proposal>(`/api/proposals/${id}/approve`, send("POST", note ? { note } : undefined)),
  sendBack: (id: number, reason: string) => json<Proposal>(`/api/proposals/${id}/send-back`, send("POST", { reason })),
};

/** What waits for a person in a project; Home has no agents, so nothing is asked for it. */
export const useProposalsForPeople = (project: number | "none") =>
  useQuery({
    queryKey: keys.waitingProposals(project === "none" ? 0 : project, true),
    queryFn: ({ signal }) => proposalsApi.waiting(Number(project), true, signal),
    enabled: project !== "none",
  });

/** All that wait in a project, whoever for. */
export const useProjectProposals = (project: number) =>
  useQuery({
    queryKey: keys.waitingProposals(project, false),
    queryFn: ({ signal }) => proposalsApi.waiting(project, false, signal),
  });

/** Those that name a task, whoever they wait for. */
export const taskProposalsQuery = (task: number) =>
  queryOptions({ queryKey: keys.taskProposals(task), queryFn: ({ signal }) => proposalsApi.ofTask(task, signal) });
export const useTaskProposals = (task: number) => useQuery(taskProposalsQuery(task));

/** What one would change: the server tries it to say so, so it is asked only for those looked at. `gone`: it left the
 * list, so it is asked until it says what became of it; then that no longer changes. */
export const useProposal = (id: number, enabled: boolean, gone: boolean) =>
  useQuery({
    queryKey: keys.proposal(id),
    queryFn: ({ signal }) => proposalsApi.one(id, signal),
    enabled: ({ state: { data } }) => (enabled || gone) && (!data || waits(data)),
    refetchInterval: ({ state: { error } }) => (gone && !error ? 1_000 : false),
  });

/** Approving changes tasks as any edit does. Offline it fails, and says so: held back, it would be sent when nobody looks
 * at the proposal any more. So does sending back. */
export function useApprove(onApproved: (done: Proposal) => void) {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: ({ id, note }: { id: number; note?: string }) => proposalsApi.approve(id, note),
    networkMode: "always",
    // Here, not where it is called: what it was called from may be gone with what it changes.
    onSuccess: onApproved,
    onSettled: invalidate,
  });
}

export function useSendBack() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: ({ id, reason }: { id: number; reason: string }) => proposalsApi.sendBack(id, reason),
    networkMode: "always",
    onSettled: invalidate,
  });
}
