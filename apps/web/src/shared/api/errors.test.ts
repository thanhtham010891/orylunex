import { describe, expect, it } from "vitest";
import { CONFLICT_TEXT, describeError } from "./errors";
import { ApiError } from "./http";

const api = (status: number, body: Record<string, unknown> = {}) =>
  new ApiError("server text", status, body.code as string | undefined, body);
const conflict = (code: string, extra: Record<string, unknown> = {}) =>
  api(409, { detail: "Task 7 is in a server sentence", code, ...extra });

describe("describeError", () => {
  it("never shows the server's text of a 409", () => {
    for (const code of [
      "version_conflict",
      "blocked",
      "duplicate_name",
      "dependency_exists",
      "dependency_cycle",
      "schedule_run",
      "schedule_limit",
      "followers_changed",
      "conflict",
      "unknown_code",
    ]) {
      expect(describeError(conflict(code))).not.toContain("server sentence");
    }
  });

  it("explains a version conflict with the one conflict text", () => {
    expect(describeError(conflict("version_conflict", { current: {} }))).toBe(CONFLICT_TEXT);
    expect(CONFLICT_TEXT).toContain("changed elsewhere");
  });

  it("names the blockers of a blocked task", () => {
    const err = conflict("blocked", {
      blockers: [
        { id: 1, title: "Design" },
        { id: 2, title: "Review" },
      ],
    });
    expect(describeError(err)).toBe('Finish "Design", "Review" first: this task is blocked.');
    expect(describeError(conflict("blocked", { blockers: [] }))).toBe(
      "Finish this task's blockers first: it is blocked.",
    );
  });

  it("explains each other conflict code", () => {
    expect(describeError(conflict("duplicate_name"))).toBe(
      "A project with this name already exists. Choose another name.",
    );
    expect(describeError(conflict("dependency_exists"))).toBe("This task is already a blocker.");
    expect(describeError(conflict("dependency_cycle"))).toContain("already waits for this one");
    expect(describeError(conflict("schedule_run"))).toContain("run of a schedule");
    expect(describeError(conflict("merging"))).toBe("Its code is being merged right now. Try again in a minute.");
    expect(describeError(conflict("schedule_limit"))).toBe(
      "There can be at most 200 schedules, those in the trash included. Delete one you no longer need, then have an admin delete it from the trash for good.",
    );
    expect(describeError(conflict("conflict"))).toContain("Reload the page");
    expect(describeError(conflict("unknown_code"))).toBe(describeError(conflict("conflict")));
  });

  it("explains missing items and refused files", () => {
    expect(describeError(api(404, { detail: "Task 9 not found" }))).toBe(
      "This item no longer exists, or it is in the trash.",
    );
    expect(describeError(api(413, { detail: "File is larger than 50 MB" }))).toBe("File is larger than 50 MB");
    expect(describeError(api(413, undefined))).toBe("The file is too large.");
    expect(describeError(api(415, { detail: "Unsupported" }))).toBe("This type of file cannot be attached.");
  });

  it("shows the sentence of a business rule the server refused", () => {
    expect(describeError(api(422, { detail: "A task cannot leave its project" }))).toBe(
      "A task cannot leave its project",
    );
  });

  it("names the fields of a validation error, not the server's messages", () => {
    const err = api(422, {
      detail: [
        { loc: ["body", "due_date"], msg: "Input should be a valid date" },
        { loc: ["body", "title"], msg: "String should have at most 100 characters" },
        { loc: ["body", "title"], msg: "again" },
      ],
    });
    expect(describeError(err)).toBe("Some values are not valid: due date, title. Check them and try again.");
    expect(describeError(api(422, { detail: [{ msg: "x" }] }))).toBe(
      "Some values are not valid. Check them and try again.",
    );
  });

  it("explains server failures, refused requests, network failures and anything else", () => {
    expect(describeError(api(500))).toBe("The server could not finish this. Try again in a moment.");
    expect(describeError(api(411))).toBe("The request was refused. Reload the page and try again.");
    expect(describeError(new TypeError("Failed to fetch"))).toBe(
      "Could not reach the server. Check your connection and try again.",
    );
    expect(describeError(new Error("boom"))).toBe("Something went wrong. Try again, or reload the page.");
    expect(describeError("text")).toBe("Something went wrong. Try again, or reload the page.");
  });

  it("says why signing in, or what only an admin may do, was refused", () => {
    const said = (status: number, code: string, more = {}) =>
      describeError(api(status, { detail: "x", code, ...more }));
    expect(said(403, "admin_only")).toBe("Only an admin can do this.");
    expect(said(401, "signed_out")).toBe("Your session has ended. Sign in, then try again.");
    expect(said(409, "actor_name_taken")).toBe("This name is taken. Choose another one.");
    expect(said(409, "orbit_not_ready", { missing: "pm" })).toBe("The project has no PM agent.");
    expect(said(409, "orbit_not_ready")).toBe("Write the configuration of orbit first.");
    expect(said(409, "orbit_on")).toBe("Orbit is on: stop it first.");
    expect(said(409, "last_admin")).toBe("This person is the last active admin: make another person admin first.");
  });
});
