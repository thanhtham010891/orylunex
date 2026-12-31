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

/** Something orbit asks the admins; and with what it is about. */
export type OrbitQuestion = Schemas["OrbitQuestionOut"];
export type OrbitQuestionDetail = Schemas["OrbitQuestionDetailOut"];

export type OrbitCommand = "start" | "restart" | "stop" | "force-stop" | "fetch";

/** A run in the log, from a Start to its end; and some of its lines. */
export type LogRun = Schemas["LogRunOut"];
export type LogPage = Schemas["LogPageOut"];
export type LogLine = Schemas["LogLineOut"];

/** What an admin decided about the reason of the last stop. */
export type Decided = Partial<Schemas["StartIn"]>;
