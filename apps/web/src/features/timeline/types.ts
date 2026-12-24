import type { components } from "../../shared/api/schema";

/** The timeline types of the API, generated from its OpenAPI document (shared/api/schema.d.ts). */
type Schemas = components["schemas"];

export type TimelineTask = Schemas["TimelineTaskOut"];
export type TimelineWarning = Schemas["TimelineWarningOut"];
/** `critical_path_days` in working days; `holidays`: the org's days off in and around the range. */
export type Timeline = Schemas["TimelineOut"];
