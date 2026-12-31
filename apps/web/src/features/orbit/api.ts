import { useMutation, useQuery } from "@tanstack/react-query";
import { ApiError, json, send } from "../../shared/api/http";
import { keys, useInvalidateAll } from "../../shared/api/keys";
import type { Note, OrbitConfiguration } from "./types";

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
