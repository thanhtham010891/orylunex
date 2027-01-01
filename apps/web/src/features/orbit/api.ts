import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { ApiError, json, qs, send } from "../../shared/api/http";
import { keys, useInvalidateAll } from "../../shared/api/keys";
import type {
  Decided,
  Note,
  Orbit,
  OrbitCommand,
  OrbitConfiguration,
  OrbitQuestion,
  OrbitQuestionDetail,
} from "./types";

/** How often an open page asks what orbit does. */
const STATE_EVERY_MS = 2_000;
/** How often it is asked where it is only marked, or something is waited for that can take minutes. */
const STATE_SLOWLY_MS = 15_000;

type Watched = boolean | "slowly";

/** What orbit does now. `watched`: asked again and again, by the page that shows it; or `slowly`; also by what it does.
 * Where orbit is not installed, never. */
export const useOrbit = (project: number, { watched }: { watched: Watched | ((orbit?: Orbit) => Watched) }) =>
  useQuery({
    queryKey: keys.orbit(project),
    queryFn: ({ signal }) => json<Orbit>(`/api/projects/${project}/orbit`, { signal }),
    refetchInterval: ({ state: { data } }) => {
      const now = typeof watched === "function" ? watched(data) : watched;
      if (now === "slowly") return data?.installed === false ? false : STATE_SLOWLY_MS;
      return now && STATE_EVERY_MS;
    },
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

/** What orbit asks about a project, the oldest first. Asked for admins only: nobody else may answer. */
export const useOrbitQuestions = (project: number | "none", admin: boolean) =>
  useQuery({
    queryKey: keys.orbitQuestions(project === "none" ? 0 : project),
    queryFn: ({ signal }) => json<OrbitQuestion[]>(`/api/orbit/questions${qs({ project })}`, { signal }),
    enabled: admin && project !== "none",
  });

/** One with what it is about; and once it is `gone` from the list, what became of it. */
export const useOrbitQuestion = (id: number, enabled: boolean, gone: boolean) =>
  useQuery({
    queryKey: keys.orbitQuestion(id),
    queryFn: ({ signal }) => json<OrbitQuestionDetail>(`/api/orbit/questions/${id}`, { signal }),
    enabled: ({ state: { data } }) => (enabled || gone) && (!data || data.state === "open"),
    refetchInterval: ({ state: { error } }) => (gone && !error ? 1_000 : false),
  });

/** Offline it fails, and says so: held back, it would be sent when nobody looks at the question any more. */
export function useAnswerOrbit() {
  const client = useQueryClient();
  return useMutation({
    mutationFn: ({ id, allow }: { id: number; allow: boolean }) =>
      json<OrbitQuestionDetail>(`/api/orbit/questions/${id}/answer`, send("POST", { allow })),
    networkMode: "always",
    onSettled: () => client.invalidateQueries({ queryKey: keys.questions }),
  });
}
