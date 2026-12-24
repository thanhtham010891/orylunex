import type { components } from "../../shared/api/schema";

/** The settings types of the API, generated from its OpenAPI document (shared/api/schema.d.ts). */
type Schemas = components["schemas"];

/** A day off besides the weekdays off; a yearly one counts only its month and day. */
export type Holiday = Schemas["HolidayOut"];
/** A status new projects start with. */
export type DefaultStatus = Schemas["DefaultStatusOut"];
/** `confirmed` is false until the settings are saved once; `today` is the org's date when the server answered. */
export type OrgSettings = Schemas["OrgSettingsOut"];

export type SettingsInput = Partial<
  Pick<OrgSettings, "timezone" | "week_start" | "trash_retention_days" | "working_days">
>;
