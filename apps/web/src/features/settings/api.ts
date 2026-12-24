import { queryOptions, useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { json, send } from "../../shared/api/http";
import { keys, useInvalidateAll } from "../../shared/api/keys";
import { orgTodayIso, setOrgPrefs } from "../../shared/lib/orgDate";
import type { DefaultStatus, Holiday, OrgSettings, SettingsInput } from "./types";

export type DefaultStatusInput = Omit<DefaultStatus, "position">;

export const settingsApi = {
  get: () => json<OrgSettings>("/api/settings"),
  /** `version` is the version the change is based on; a newer stored version gives a 409. */
  update: (version: number, data: SettingsInput) =>
    json<OrgSettings>("/api/settings", send("PATCH", { ...data, version })),
  /** Replaces the holidays; uses (and bumps) the settings' version. */
  setHolidays: (version: number, holidays: Holiday[]) =>
    json<OrgSettings>("/api/settings/holidays", send("PUT", { version, holidays })),
  /** Replaces the statuses new projects start with; uses (and bumps) the settings' version. */
  setDefaultStatuses: (version: number, statuses: DefaultStatusInput[]) =>
    json<OrgSettings>("/api/settings/default-statuses", send("PUT", { version, statuses })),
};

/** Settings change rarely: kept for a long time, refetched after a save. */
export const settingsQuery = queryOptions({
  queryKey: keys.settings,
  queryFn: settingsApi.get,
  staleTime: 10 * 60_000,
});
export const useSettings = () => useQuery(settingsQuery);

export function useUpdateSettings() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: ({ version, data }: { version: number; data: SettingsInput }) => settingsApi.update(version, data),
    // Every "today" and purge date may move: refetch everything.
    onSettled: invalidate,
  });
}

export function useSetHolidays() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: ({ version, holidays }: { version: number; holidays: Holiday[] }) =>
      settingsApi.setHolidays(version, holidays),
    // The critical path of every timeline may change.
    onSettled: invalidate,
  });
}

export function useSetDefaultStatuses() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: ({ version, statuses }: { version: number; statuses: DefaultStatusInput[] }) =>
      settingsApi.setDefaultStatuses(version, statuses),
    onSettled: invalidate,
  });
}

/**
 * The org's date (YYYY-MM-DD), called by the layout. It hands the org's zone and week start to the date helpers;
 * `ready` is false until the settings are loaded (or failed to load), so pages render with the org's values
 * from the start. When the org's date changes (midnight in the org's zone), every query is refetched, so the
 * pages that show "today", "due today" or "overdue" render again without losing what is being typed.
 */
export function useOrgToday(): { today: string; ready: boolean } {
  const { data, isPending } = useSettings();
  if (data) setOrgPrefs(data);
  const today = orgTodayIso();
  const invalidate = useInvalidateAll();
  const [, setTick] = useState(0);
  const [first] = useState(today);
  useEffect(() => {
    // Looked at now and then, not at a time computed once: the org's zone may come after the page, or change.
    const timer = window.setInterval(() => {
      if (orgTodayIso() !== today) setTick((n) => n + 1);
    }, 30_000);
    return () => window.clearInterval(timer);
  }, [today]);
  useEffect(() => {
    if (today !== first) void invalidate();
  }, [today, first, invalidate]);
  return { today, ready: !isPending };
}
