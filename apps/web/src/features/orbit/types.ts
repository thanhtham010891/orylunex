import type { components } from "../../shared/api/schema";

type Schemas = components["schemas"];

/** What is said about the configuration, with its key and line where they are known. */
export type Note = Schemas["NoteOut"];

/** The configuration of a project's orbit; version 0 when there is none yet. `id` is the project's. */
export type OrbitConfiguration = Schemas["ConfigurationOut"] & { id: number };
