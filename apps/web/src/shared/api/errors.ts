/**
 * The one place that turns a failed request into text for the user.
 * 409s are read from their `code` and structured fields, never from the server's text.
 */
import { ApiError, blockersOf } from "./http";
import { LIMITS } from "./limits";

/** Written once for every edit of a versioned object. The failed mutation refetches, so the screen is current. */
export const CONFLICT_TEXT = "This was changed elsewhere. The latest version is now shown: please try again.";

const BY_CODE: Record<string, (err: ApiError) => string> = {
  version_conflict: () => CONFLICT_TEXT,
  blocked: (err) => {
    const titles = (blockersOf(err) ?? []).map((b) => `"${b.title}"`);
    return titles.length
      ? `Finish ${titles.join(", ")} first: this task is blocked.`
      : "Finish this task's blockers first: it is blocked.";
  },
  duplicate_name: () => "A project with this name already exists. Choose another name.",
  dependency_exists: () => "This task is already a blocker.",
  dependency_cycle: () => "That task already waits for this one, directly or through other tasks. Choose another task.",
  schedule_run: () => "This task is a run of a schedule. Skip the run, or change the schedule instead.",
  followers_changed: () =>
    "The tasks that follow, or the working days, changed in the meantime, so none was moved. Check their dates and move them again.",
  actor_name_taken: (err) =>
    typeof err.body?.name === "string"
      ? `'${err.body.name}' is already taken: choose another name.`
      : "This name is taken. Choose another one.",
  agent_has_work: () => "It did some work, which keeps its name: disable it instead.",
  one_pm: (err) => {
    const text = (field: string) => (typeof err.body?.[field] === "string" ? err.body[field] : "");
    return `Project ${text("project")} already has a PM: ${text("pm")}. Take that agent out of the project first.`;
  },
  wrong_password: () => "The current password is wrong.",
  link_gone: () => "This link no longer works: ask for a new one.",
  last_admin: (err) =>
    `${typeof err.body?.name === "string" ? err.body.name : "This person"} is the last active admin: make another person admin first.`,
  already_decided: () => "This was decided in the meantime, or replaced by a newer proposal.",
  agents_paused: () => "The agents of this project are paused: resume them in its settings first.",
  orbit_not_ready: (err) =>
    err.body?.missing === "pm" ? "The project has no PM agent." : "Write the configuration of orbit first.",
  orbit_question_closed: () => "It was answered in the meantime, or is no longer asked.",
  orbit_on: () => "Orbit is on: stop it first.",
  merging: () => "Its code is being merged right now. Try again in a minute.",
  schedule_limit: () =>
    `There can be at most ${LIMITS.schedules} schedules, those in the trash included. Delete one you no longer need, then have an admin delete it from the trash for good.`,
};
const OTHER_CONFLICT = () => "This clashes with a change made elsewhere. Reload the page and try again.";

/** The fields named by FastAPI's list of validation issues, as words ("due date"). */
function invalidFields(body: Record<string, unknown> | undefined): string[] {
  const detail = body?.detail;
  if (!Array.isArray(detail)) return [];
  const fields = detail.map((issue: { loc?: unknown }) =>
    (Array.isArray(issue.loc) ? issue.loc : [])
      .filter((part): part is string => typeof part === "string" && part !== "body" && part !== "query")
      .join(" ")
      .replaceAll("_", " "),
  );
  return [...new Set(fields.filter(Boolean))];
}

/** Refusals that are no conflict, by their code. */
const REFUSED: Record<string, string> = {
  sign_in_failed: "The name or the password is wrong.",
  signed_out: "Your session has ended. Sign in, then try again.",
  admin_only: "Only an admin can do this.",
  too_many_attempts: "Too many attempts from this address: wait a minute, then try again.",
  orbit_away: "The orbit service does not answer.",
  orbit_configuration: "The saved configuration of orbit is not right. See what is wrong under Configuration.",
  busy: "Orylunex is checking other passwords: try again in a moment.",
};

function describeApiError(err: ApiError): string {
  const refused = REFUSED[err.code ?? ""];
  if (refused) return refused;
  if (err.status === 409) return (BY_CODE[err.code ?? ""] ?? OTHER_CONFLICT)(err);
  if (err.status === 404) return "This item no longer exists, or it is in the trash.";
  // The server says which limit: of this type of file, or of all files together.
  if (err.status === 413) return typeof err.body?.detail === "string" ? err.body.detail : "The file is too large.";
  if (err.status === 415) return "This type of file cannot be attached.";
  if (err.status === 422) {
    // A business rule the server refused: its sentence is written for people.
    if (typeof err.body?.detail === "string") return err.body.detail;
    const fields = invalidFields(err.body);
    return fields.length
      ? `Some values are not valid: ${fields.join(", ")}. Check them and try again.`
      : "Some values are not valid. Check them and try again.";
  }
  if (err.status >= 500) return "The server could not finish this. Try again in a moment.";
  return "The request was refused. Reload the page and try again.";
}

/** The text to show for `err`: in a toast, next to a form, or in a query's error state. */
export function describeError(err: unknown): string {
  if (err instanceof ApiError) return describeApiError(err);
  // `fetch` rejects with a TypeError when the server cannot be reached.
  if (err instanceof TypeError) return "Could not reach the server. Check your connection and try again.";
  return "Something went wrong. Try again, or reload the page.";
}
