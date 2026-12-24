import type { components } from "../../shared/api/schema";

/** A report the PM agent of a project posted to the people; `author` is null once
 * the agent is deleted. */
export type Report = components["schemas"]["ReportOut"];
