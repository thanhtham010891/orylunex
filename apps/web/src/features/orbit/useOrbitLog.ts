import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { type RefObject, useCallback, useEffect, useRef } from "react";
import { json, qs } from "../../shared/api/http";
import { keys } from "../../shared/api/keys";
import type { LogPage, LogRun } from "./types";

/** How often an open log asks for new lines: while orbit is on, and while it is off, as somebody may start it. */
const WHILE_ON_MS = 2_000;
const WHILE_OFF_MS = 10_000;
/** The most lines a page follows: the oldest of them leave it, and come back with Show earlier lines. Who reads further
 * up keeps theirs, up to `HELD`. */
const FOLLOWED = 2_000;
const HELD = 10_000;
/** So many answers in a row that are full: the page is far behind, and begins at the end again. */
const FAR_BEHIND = 5;

export interface LogFilter {
  task?: number;
  errors: boolean;
}

interface Part {
  project: number;
  run: string;
  filter: LogFilter;
}

const path = (project: number) => `/api/projects/${project}/orbit/log`;
const keyOf = ({ project, run, filter }: Part) => keys.orbitLog(project, run, filter.task ?? 0, filter.errors);
const read = (
  { project, run, filter }: Part,
  place: { before?: number; after?: number } = {},
  signal?: AbortSignal,
): Promise<LogPage> =>
  json(`${path(project)}/${run}${qs({ ...place, task: filter.task, errors: filter.errors || undefined })}`, { signal });

/** The runs whose log is kept, the newest first. */
export function useLogRuns(project: number, on: boolean) {
  const client = useQueryClient();
  const was = useRef(on);
  // It went on or off: what it said of that is asked for at once, and not at the next turn of the slow clock.
  useEffect(() => {
    if (was.current !== on) void client.invalidateQueries({ queryKey: keys.orbitLog(project) });
    was.current = on;
  }, [client, project, on]);
  return useQuery({
    queryKey: keys.orbitLog(project),
    queryFn: ({ signal }) => json<LogRun[]>(path(project), { signal }),
    refetchInterval: on ? WHILE_ON_MS : WHILE_OFF_MS,
  });
}

/** The lines of one run, from its end: what is new is asked for and added, never the whole again. `newest`: more can
 * come. `following`: whether the reader is at the end. */
export function useLogLines(
  part: Part,
  { on, newest, following }: { on: boolean; newest: boolean; following: RefObject<boolean> },
) {
  const client = useQueryClient();
  const key = keyOf(part);
  return useQuery({
    queryKey: key,
    queryFn: async ({ signal }) => {
      let known = client.getQueryData<LogPage>(key);
      for (let round = 0; known && round < FAR_BEHIND; round++) {
        const came = await read(part, { after: known.end }, signal);
        // Earlier lines may have come meanwhile.
        known = withNew(client.getQueryData<LogPage>(key) ?? known, came, following.current ? FOLLOWED : HELD);
        client.setQueryData(key, known);
        if (!came.rest) return known;
      }
      return read(part, {}, signal);
    },
    staleTime: 0,
    refetchInterval: newest && (on ? WHILE_ON_MS : WHILE_OFF_MS),
  });
}

/** Adds the lines before those that are shown. */
export function useEarlierLines(part: Part) {
  const client = useQueryClient();
  const key = keyOf(part);
  return useMutation({
    mutationFn: async () => {
      // The oldest lines may leave the page while these are on their way: they would leave a hole, so again then.
      for (let round = 0; round < 3; round++) {
        const known = client.getQueryData<LogPage>(key);
        if (!known?.earlier) return;
        const came = await read(part, { before: known.start });
        const now = client.getQueryData<LogPage>(key);
        if (now?.start !== came.end) continue;
        const { start, earlier } = came;
        client.setQueryData<LogPage>(key, { ...now, lines: [...came.lines, ...now.lines], start, earlier });
        return;
      }
    },
  });
}

/** What is shown now, for a copy of it. */
export function useShownLines(part: Part): () => LogPage | undefined {
  const client = useQueryClient();
  const { project, run, filter } = part;
  const { task, errors } = filter;
  return useCallback(
    () => client.getQueryData<LogPage>(keyOf({ project, run, filter: { task, errors } })),
    [client, project, run, task, errors],
  );
}

function withNew(known: LogPage, came: LogPage, most: number): LogPage {
  const all = [...known.lines, ...came.lines];
  const lines = all.slice(-most);
  const cut = lines.length < all.length && lines[0];
  return { ...known, lines, end: came.end, ...(cut && { start: cut.place, earlier: true }) };
}
