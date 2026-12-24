import { useQuery } from "@tanstack/react-query";
import { json } from "../../shared/api/http";
import { keys } from "../../shared/api/keys";
import type { components } from "../../shared/api/schema";

/** A Claude Code session of an agent that runs, or that needs somebody, as its runner tells. */
export type AgentSession = components["schemas"]["AgentSessionOut"];

/** One tool a session used: a command, a file it changed. */
export type SessionStep = components["schemas"]["SessionStepOut"];

/** They make no event. A ring of the server asks sooner (`useLiveUpdates`); their minutes grow with none. */
export const SESSIONS_EVERY_MS = 30_000;

/** The sessions `pick` chooses, asked again every 30 seconds while the tab is shown; none while they cannot be read:
 * one that ended would look alive. One request for all who ask. */
export function useAgentSessions(pick: (session: AgentSession) => boolean): AgentSession[] {
  const { data, isError, isPaused } = useQuery({
    queryKey: keys.agentSessions,
    queryFn: ({ signal }) => json<AgentSession[]>("/api/team/sessions", { signal }),
    refetchInterval: SESSIONS_EVERY_MS,
    retry: false,
    select: (all) => all.filter(pick),
    // The line is simply not there.
    meta: { ownNotice: true },
  });
  return isError || isPaused ? [] : (data ?? []);
}

/** The last steps of a session, the newest last; asked again as the sessions are. */
export function useSessionSteps(id: string): SessionStep[] {
  const { data, isError, isPaused } = useQuery({
    queryKey: keys.sessionSteps(id),
    queryFn: ({ signal }) => json<SessionStep[]>(`/api/team/sessions/${id}/steps`, { signal }),
    refetchInterval: SESSIONS_EVERY_MS,
    retry: false,
    // The panel is simply not there: old steps would look like those of now.
    meta: { ownNotice: true },
  });
  return isError || isPaused ? [] : (data ?? []);
}
