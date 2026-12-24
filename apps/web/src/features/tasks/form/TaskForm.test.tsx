import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { fromDayNumber, dayNumber } from "../../../shared/lib/dates";
import { orgTodayIso } from "../../../shared/lib/orgDate";
import { fakeApi, renderApp } from "../../../shared/test/render";
import { makeTask } from "../testing";
import { TaskForm } from "./TaskForm";

const mine = makeTask({ id: 3, title: "Mine", version: 5 });
const theirs = makeTask({ id: 3, title: "Theirs", description: "Added elsewhere", version: 7 });

/** A server that refuses the first save with a conflict, then accepts. */
function conflictOnce() {
  let saves = 0;
  return fakeApi({
    "GET /api/projects": () => ({ body: [] }),
    "PATCH /api/tasks/3": ({ body }) =>
      ++saves === 1
        ? { status: 409, body: { detail: "changed", code: "version_conflict", current: theirs } }
        : { body: makeTask({ id: 3, ...(body as object), version: 8 }) },
  });
}

function editAndSave(title: string) {
  renderApp(<TaskForm task={mine} presetProject={null} presetType="normal" />, {
    route: "/tasks/3/edit",
    path: "/tasks/:taskId/edit",
  });
  const form = screen.getByRole("form", { name: "Edit task" });
  fireEvent.change(within(form).getByLabelText(/^Title/), { target: { value: title } });
  fireEvent.click(within(form).getByRole("button", { name: "Save changes" }));
}

describe("TaskForm", () => {
  it("offers the tags already in use that start like the one being typed", async () => {
    fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "GET /api/tags": () => ({
        body: [
          { name: "work", tasks: 9 },
          { name: "urgent", tasks: 3 },
          { name: "unread", tasks: 1 },
          { name: "home", tasks: 1 },
        ],
      }),
    });
    renderApp(<TaskForm task={null} presetProject={null} presetType="normal" />);
    const tags = screen.getByLabelText("Tags");
    fireEvent.change(tags, { target: { value: "work, ur" } });
    // "work" is there already, and "home" does not start like "ur".
    const offered = await screen.findByRole("group", { name: "Tags in use" });
    expect(
      within(offered)
        .getAllByRole("button")
        .map((b) => b.textContent),
    ).toEqual(["#urgent3"]);
    fireEvent.click(within(offered).getByRole("button", { name: "Add the tag urgent, on 3 tasks" }));
    expect((tags as HTMLInputElement).value).toBe("work, urgent, ");
    expect(document.activeElement).toBe(tags);
    expect(screen.queryByRole("group", { name: "Tags in use" })).toBeNull();
  });

  it("sets a date with one click, and the time can follow", () => {
    fakeApi({ "GET /api/projects": () => ({ body: [] }) });
    renderApp(<TaskForm task={null} presetProject={null} presetType="normal" />);
    const tomorrow = fromDayNumber(dayNumber(orgTodayIso()) + 1);
    const dates = screen.getByRole("group", { name: "Due: quick dates" });
    fireEvent.click(within(dates).getByRole("button", { name: /^Due tomorrow, / }));
    expect(screen.getByLabelText<HTMLInputElement>(/^Due$/).value).toBe(tomorrow);
    expect(screen.getByLabelText<HTMLInputElement>("Due time (optional)").disabled).toBe(false);
    const starts = screen.getByRole("group", { name: "Start: quick dates" });
    fireEvent.click(within(starts).getByRole("button", { name: /^Start today, / }));
    expect(screen.getByLabelText<HTMLInputElement>(/^Start$/).value).toBe(orgTodayIso());
  });

  it("never cuts a long description: it says how much to remove and saves nothing", async () => {
    const calls = fakeApi({ "GET /api/projects": () => ({ body: [] }) });
    renderApp(<TaskForm task={mine} presetProject={null} presetType="normal" />);
    const box = screen.getByLabelText("Description");
    // A browser cuts pasted text at maxlength without a word.
    expect(box.hasAttribute("maxlength")).toBe(false);
    fireEvent.change(box, { target: { value: "x".repeat(50_001) } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByText("At most 50,000 characters: remove 1.")).toBeTruthy();
    expect(box.getAttribute("aria-invalid")).toBe("true");
    expect(calls.filter((c) => c.method === "PATCH")).toEqual([]);
  });

  it("saves with the version it was loaded at, then goes to the task", async () => {
    const calls = fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "PATCH /api/tasks/3": ({ body }) => ({ body: makeTask({ id: 3, ...(body as object), version: 6 }) }),
    });
    editAndSave("Renamed");
    expect((await screen.findByTestId("landed")).textContent).toBe("/tasks/3");
    expect(calls.filter((c) => c.method === "PATCH").map((c) => c.body)).toEqual([
      expect.objectContaining({ title: "Renamed", version: 5 }),
    ]);
  });

  it("after a conflict, keeps my changes and saves them against the latest version", async () => {
    const calls = conflictOnce();
    editAndSave("My title");
    const dialog = await screen.findByTestId("conflict-dialog");
    expect(within(dialog).getByText("My title")).toBeTruthy();
    expect(within(dialog).getByText("Theirs")).toBeTruthy();
    fireEvent.click(within(dialog).getByRole("button", { name: "Keep my changes" }));
    expect((await screen.findByTestId("landed")).textContent).toBe("/tasks/3");
    const patches = calls.filter((c) => c.method === "PATCH").map((c) => c.body);
    expect(patches).toEqual([
      expect.objectContaining({ title: "My title", version: 5 }),
      expect.objectContaining({ title: "My title", version: 7 }),
    ]);
  });

  it("after a conflict, loads the latest version into the form", async () => {
    const calls = conflictOnce();
    editAndSave("My title");
    const dialog = await screen.findByTestId("conflict-dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Use latest version" }));
    await waitFor(() => expect(screen.getByLabelText<HTMLInputElement>(/^Title/).value).toBe("Theirs"));
    expect(screen.getByLabelText<HTMLTextAreaElement>(/^Description/).value).toBe("Added elsewhere");
    expect(calls.filter((c) => c.method === "PATCH")).toHaveLength(1);
  });

  it("shows a validation error at its field without asking the server", async () => {
    const calls = fakeApi({ "GET /api/projects": () => ({ body: [] }) });
    renderApp(<TaskForm task={null} presetProject={null} presetType="milestone" />);
    fireEvent.click(screen.getByRole("button", { name: "Create milestone" }));
    expect(await screen.findByText("A milestone needs a date.")).toBeTruthy();
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });
});
