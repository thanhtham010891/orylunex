import type { components } from "../../shared/api/schema";

/** A question an agent asked about a task; `answer` is null while it waits. */
export type Question = components["schemas"]["QuestionOut"];

/** How many questions and proposals wait in one project, or in Home (null). */
export type WaitingCount = components["schemas"]["WaitingCountOut"];
