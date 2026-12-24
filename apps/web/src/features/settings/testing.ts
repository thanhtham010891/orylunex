/** Test data of the org's settings (used by tests only). */
import type { OrgSettings } from "./types";

export const makeSettings = (fields: Partial<OrgSettings> = {}): OrgSettings => ({
  timezone: "Asia/Ho_Chi_Minh",
  week_start: 0,
  trash_retention_days: 30,
  working_days: [0, 1, 2, 3, 4],
  confirmed: true,
  version: 4,
  updated_at: "2026-12-01T00:00:00+00:00",
  today: "2026-12-12",
  holidays: [],
  default_statuses: [],
  ...fields,
});
