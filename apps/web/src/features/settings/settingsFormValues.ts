import { LIMITS } from "../../shared/api/limits";
import type { OrgSettings, SettingsInput } from "./types";

/* The values and validation of the settings form. */

export interface SettingsValues {
  timezone: string;
  weekStart: 0 | 6;
  /** As typed: checked by `retentionError`. */
  retention: string;
  workingDays: number[];
}

export const settingsValues = (settings: OrgSettings): SettingsValues => ({
  timezone: settings.timezone,
  weekStart: settings.week_start,
  retention: String(settings.trash_retention_days),
  workingDays: settings.working_days,
});

export function retentionError(values: SettingsValues): string {
  const days = Number(values.retention);
  return Number.isInteger(days) && days >= LIMITS.trashRetentionMin && days <= LIMITS.trashRetentionMax
    ? ""
    : `Between ${LIMITS.trashRetentionMin} and ${LIMITS.trashRetentionMax} days.`;
}

/**
 * The fields that differ from the saved settings. Saving unchanged settings still confirms them (the banner goes
 * away), so unconfirmed settings send their time zone; confirmed and unchanged ones give null: nothing to send.
 */
export function settingsChanges(values: SettingsValues, base: OrgSettings): SettingsInput | null {
  const data: SettingsInput = {};
  const days = Number(values.retention);
  if (values.timezone !== base.timezone) data.timezone = values.timezone;
  if (values.weekStart !== base.week_start) data.week_start = values.weekStart;
  if (days !== base.trash_retention_days) data.trash_retention_days = days;
  if (values.workingDays.join() !== base.working_days.join()) data.working_days = values.workingDays;
  if (Object.keys(data).length) return data;
  return base.confirmed ? null : { timezone: values.timezone };
}
