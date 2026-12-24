import type { components } from "../../shared/api/schema";

/** The dependency types of the API, generated from its OpenAPI document (shared/api/schema.d.ts). */
type Schemas = components["schemas"];

export type Dependencies = Schemas["DependenciesOut"];
export type Shift = Schemas["ShiftOut"];
