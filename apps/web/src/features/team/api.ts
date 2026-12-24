import { useQuery } from "@tanstack/react-query";
import { json, qs } from "../../shared/api/http";
import { keys } from "../../shared/api/keys";
import type { AgentPresence, TeamMember } from "./types";

/** How often an open Activity page asks for the agents' states: they make no event. A ring of the
 * server asks sooner (`useLiveUpdates`); their minutes grow with none. */
export const PRESENCE_EVERY_MS = 30_000;

/** A request for the states that takes longer is given up: over a VPN that dropped, it might never end. */
export const PRESENCE_WITHIN_MS = 10_000;

export const teamApi = {
  members: (project: number | "none" | undefined, signal?: AbortSignal) =>
    json<TeamMember[]>(`/api/team${qs({ project })}`, { signal }),
  presence: async (project: number | undefined, signal: AbortSignal) => {
    const late = new AbortController();
    const timer = setTimeout(() => late.abort(), PRESENCE_WITHIN_MS);
    try {
      return await json<AgentPresence[]>(`/api/team/presence${qs({ project })}`, {
        signal: AbortSignal.any([signal, late.signal]),
      });
    } finally {
      clearTimeout(timer);
    }
  },
};

/** Every actor and its work (in one project, or in Home): the people first, then the agents, the latest active first. */
export const useTeam = (project?: number | "none") =>
  useQuery({ queryKey: keys.team(project), queryFn: ({ signal }) => teamApi.members(project, signal) });

/** Each agent's state, of a project's agents when given (Home and the whole org: every agent), asked again every 30
 * seconds while the tab is shown. `unread`: they cannot be read now (an error, no answer in time, the browser offline),
 * so those read before are no longer true. Not retried: the next ask comes soon. */
export function usePresence(project?: number | "none") {
  const only = typeof project === "number" ? project : undefined;
  const { data, isError, isPaused } = useQuery({
    queryKey: keys.presence(only),
    queryFn: ({ signal }) => teamApi.presence(only, signal),
    refetchInterval: PRESENCE_EVERY_MS,
    retry: false,
    // The page says it itself.
    meta: { ownNotice: true },
  });
  return { data, unread: isError || isPaused };
}
