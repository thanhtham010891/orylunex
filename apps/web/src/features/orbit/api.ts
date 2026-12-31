import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, json, send } from "../../shared/api/http";
import { keys, useInvalidateAll } from "../../shared/api/keys";
import type { Decided, Note, Orbit, OrbitCommand, OrbitConfiguration } from "./types";

/** How often an open page asks what orbit does. */
const STATE_EVERY_MS = 2_000;

/** What orbit does now. `watched`: asked again and again, by the page that shows it. */
export const useOrbit = (project: number, { watched }: { watched: boolean }) =>
  useQuery({
    queryKey: keys.orbit(project),
    queryFn: ({ signal }) => json<Orbit>(`/api/projects/${project}/orbit`, { signal }),
    refetchInterval: watched && STATE_EVERY_MS,
  });

/** Tells orbit something; the answer is its state after that. */
export function useOrbitCommand(project: number) {
  const client = useQueryClient();
  const key = keys.orbit(project);
  return useMutation({
    mutationFn: ({ name, decided }: { name: OrbitCommand; decided?: Decided }) =>
      json<Orbit>(
        `/api/projects/${project}/orbit/${name}`,
        send("POST", name === "start" ? (decided ?? {}) : undefined),
      ),
    onSuccess: async (orbit) => {
      await client.cancelQueries({ queryKey: key }); // asked before the command: it would show the state before it
      client.setQueryData(key, orbit);
    },
    onError: () => client.invalidateQueries({ queryKey: key }),
    onSettled: () => void client.invalidateQueries({ queryKey: keys.projectHistory(project) }),
  });
}

const path = (project: number) => `/api/projects/${project}/orbit/configuration`;
const of = (project: number, answer: Promise<Omit<OrbitConfiguration, "id">>): Promise<OrbitConfiguration> =>
  answer.then((configuration) => ({ ...configuration, id: project }));

export const useOrbitConfiguration = (project: number) =>
  useQuery({
    queryKey: keys.orbitConfiguration(project),
    queryFn: ({ signal }) => of(project, json(path(project), { signal })),
  });

export function useSaveOrbitConfiguration(project: number) {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: (data: { text: string; version: number }) => of(project, json(path(project), send("PUT", data))),
    onSettled: invalidate,
  });
}

/** What is wrong with a configuration that was not saved, or null for any other error. */
export const problemsOf = (err: unknown): Note[] | null =>
  err instanceof ApiError && err.code === "orbit_configuration" ? (err.body?.problems as Note[]) : null;
