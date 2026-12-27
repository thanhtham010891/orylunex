import { useMutation, useQuery } from "@tanstack/react-query";
import { json, request, send } from "../../shared/api/http";
import { keys, useInvalidateAll } from "../../shared/api/keys";
import type {
  Agent,
  AgentAccess,
  AgentCreate,
  AgentSettings,
  AgentWithToken,
  OrbitFile,
  OrbitFileRequest,
  Team,
  TeamLimits,
} from "./types";

export const agentsApi = {
  list: (signal?: AbortSignal) => json<Agent[]>("/api/agents", { signal }),
  add: (data: AgentCreate) => json<AgentWithToken>("/api/agents", send("POST", data)),
  setAccess: (id: string, data: AgentAccess) => json<Agent>(`/api/agents/${id}/access`, send("PUT", data)),
  /** A new token: the one before stops working at once. `version`: the agent's, as shown. */
  newToken: (id: string, version: number) => json<AgentWithToken>(`/api/agents/${id}/token`, send("POST", { version })),
  setDisabled: (id: string, disabled: boolean, version: number) =>
    json<Agent>(`/api/agents/${id}/${disabled ? "disable" : "enable"}`, send("POST", { version })),
  remove: (id: string) => request(`/api/agents/${id}`, send("DELETE")),
  team: (project: number, signal?: AbortSignal) => json<Team>(`/api/projects/${project}/team`, { signal }),
  setLimits: (project: number, data: TeamLimits) =>
    json<Team>(`/api/projects/${project}/team/limits`, send("PUT", data)),
  dismiss: (project: number, actor: number) => request(`/api/projects/${project}/team/${actor}`, send("DELETE")),
  settings: (signal?: AbortSignal) => json<AgentSettings>("/api/agents/settings", { signal }),
  orbitFile: (project: number, data: OrbitFileRequest) =>
    json<OrbitFile>(`/api/projects/${project}/orbit-file`, send("POST", data)),
};

export const useAgents = () => useQuery({ queryKey: keys.agents, queryFn: ({ signal }) => agentsApi.list(signal) });

/** Every change of an agent: its name and role show on tasks, in the history and on the Activity page. `shownOnce`: the
 * answer holds a token, shown as soon as it is there, whatever the lists take. */
function useAgentMutation<A, R>(fn: (args: A) => Promise<R>, shownOnce = false) {
  const invalidate = useInvalidateAll();
  return useMutation({ mutationFn: fn, onSettled: shownOnce ? () => void invalidate() : invalidate });
}

export const useAddAgent = () => useAgentMutation(agentsApi.add, true);
export const useSetAccess = () =>
  useAgentMutation(({ id, access }: { id: string; access: AgentAccess }) => agentsApi.setAccess(id, access));
export const useNewToken = () =>
  useAgentMutation(({ id, version }: { id: string; version: number }) => agentsApi.newToken(id, version), true);
export const useSetDisabled = () =>
  useAgentMutation(({ id, disabled, version }: { id: string; disabled: boolean; version: number }) =>
    agentsApi.setDisabled(id, disabled, version),
  );
export const useRemoveAgent = () => useAgentMutation(agentsApi.remove);

export const useAgentSettings = () =>
  useQuery({ queryKey: keys.agentSettings, queryFn: ({ signal }) => agentsApi.settings(signal) });

/** The file of Start orbit. Its answer holds tokens: it is dropped as soon as the dialog resets the mutation
 * (`gcTime: 0`), never cached. New tokens change the agents' versions, so everything is refreshed after. */
export function useOrbitFile() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: ({ project, data }: { project: number; data: OrbitFileRequest }) => agentsApi.orbitFile(project, data),
    // Offline it fails, and says so: held back, it would be sent when nobody waits for its tokens any more.
    networkMode: "always",
    // Not awaited: the file is shown as soon as it is there, whatever the lists take.
    onSettled: () => void invalidate(),
    gcTime: 0,
  });
}

export const useTeam = (project: number) =>
  useQuery({ queryKey: keys.projectTeam(project), queryFn: ({ signal }) => agentsApi.team(project, signal) });

/** The agents that can work on the tasks of a project: its PM and its teammates. Undefined until they are read, and
 * without a project. */
export const useTeamAgents = (project: number | undefined): number[] | undefined =>
  useQuery({
    queryKey: keys.projectTeam(project ?? 0),
    queryFn: ({ signal }) => agentsApi.team(project ?? 0, signal),
    enabled: project !== undefined,
    select: ({ lead, teammates }) => [lead, ...teammates].flatMap((a) => (a && !a.disabled ? [a.id] : [])),
  }).data;

/** The agents a comment on a task of the project can call: its PM, and the teammate that has the task (`assignee`). */
export const useAgentsToCall = (project: number | undefined, assignee: number | undefined): number[] | undefined =>
  useQuery({
    queryKey: keys.projectTeam(project ?? 0),
    queryFn: ({ signal }) => agentsApi.team(project ?? 0, signal),
    enabled: project !== undefined,
    select: ({ lead, teammates }) =>
      [lead, ...teammates.filter((a) => a.id === assignee)].flatMap((a) => (a && !a.disabled ? [a.id] : [])),
  }).data;

/** Whether an agent that may work leads the project; false until it is read, and without a project. */
export const useHasLead = (project: number | undefined): boolean =>
  useQuery({
    queryKey: keys.projectTeam(project ?? 0),
    queryFn: ({ signal }) => agentsApi.team(project ?? 0, signal),
    enabled: project !== undefined,
    select: ({ lead }) => !!lead && !lead.disabled,
  }).data ?? false;

/** Makes the PM of a project. Its token is dropped: Start orbit makes the one that is used. */
export const useAddLead = () =>
  useAgentMutation(({ project, name }: { project: number; name: string }) =>
    agentsApi.add({ name, projects: [{ project_id: project, role: "pm" }] }).then(() => undefined),
  );
export const useSetLimits = () =>
  useAgentMutation(({ project, limits }: { project: number; limits: TeamLimits }) =>
    agentsApi.setLimits(project, limits),
  );
export const useDismiss = () =>
  useAgentMutation(({ project, actor }: { project: number; actor: number }) => agentsApi.dismiss(project, actor));
