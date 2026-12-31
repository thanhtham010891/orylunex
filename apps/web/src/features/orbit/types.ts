import type { components } from "../../shared/api/schema";

type Schemas = components["schemas"];

/** What is said about the configuration, with its key and line where they are known. */
export type Note = Schemas["NoteOut"];

/** The configuration of a project's orbit; version 0 when there is none yet. `id` is the project's. */
export type OrbitConfiguration = Schemas["ConfigurationOut"] & { id: number };

/** What a project's orbit does now, as everybody may see it; `about` and why the repository is unread for admins. */
export type Orbit = Schemas["OrbitOut"];

export type OrbitCode = Schemas["CodeOut"];
export type OrbitMilestone = Schemas["MilestoneOut"];

export type OrbitCommand = "start" | "restart" | "stop" | "force-stop" | "fetch";

/** What an admin decided about the reason of the last stop. */
export type Decided = Partial<Schemas["StartIn"]>;
