import { useQuery } from "@tanstack/react-query";
import type { components } from "../../shared/api/schema";
import { json } from "../../shared/api/http";
import { keys } from "../../shared/api/keys";

/** How the daily backups go, for admins only. Apart from `api.ts`, which every page loads first. */
export type Backups = components["schemas"]["BackupsOut"];

/** The first one, being made: no backup is known, and nothing went wrong. */
export const isFirst = (backups: Backups) => backups.kept > 0 && !backups.latest && !backups.problem;

export const useBackups = () =>
  useQuery({
    queryKey: keys.backups,
    queryFn: () => json<Backups>("/api/backups"),
    refetchInterval: ({ state: { data } }) => (data && isFirst(data) ? 3000 : data?.problem ? 60_000 : false),
  });
