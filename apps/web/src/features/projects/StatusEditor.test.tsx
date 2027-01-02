import type { QueryClient } from "@tanstack/react-query";
import { act, fireEvent, screen, within, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { CONFLICT_TEXT } from "../../shared/api/errors";
import { keys } from "../../shared/api/keys";
import { fakeApi, renderApp } from "../../shared/test/render";
import { useProject } from "./api";
import { StatusEditor } from "./StatusEditor";
import { DEV_STATUSES, makeProject } from "./testing";
import type { Project } from "./types";

const sent = (calls: ReturnType<typeof fakeApi>) =>
  calls.find((c) => c.method === "PUT")?.body as
    { version: number; statuses: { id?: number; name: string; category: string }[] } | undefined;

/** The editor's own Save button (the confirmation dialog has one too). */
function save() {
  fireEvent.click(screen.getAllByText("Save statuses").find((b) => !b.closest("dialog"))!);
}

function addTo(category: string, name: string) {
  const group = screen.getByRole("group", { name: new RegExp(`^${category}`) });
  const add = within(group).getByRole("button", { name: `Add a status to ${category}` });
  // A small + beside the category's name, not a row of its own under every category.
  expect(add.closest("legend")).not.toBeNull();
  fireEvent.click(add);
  const inputs = group.querySelectorAll("input");
  fireEvent.change(inputs[inputs.length - 1]!, { target: { value: name } });
}

/** The editor over the cached project, as the project's settings shows it: a refetch gives it a new project. */
function Live() {
  const { data } = useProject(1);
  return data ? <StatusEditor project={data} /> : null;
}

/** The project as a refetch brings it; the query tells its observers on the next tick. */
async function refetched(client: QueryClient, project: Project) {
  await act(async () => {
    client.setQueryData(keys.project(1), project);
    await new Promise((resolve) => setTimeout(resolve, 0));
  });
}

/** The statuses after someone else renamed "To do". */
const RENAMED = DEV_STATUSES.map((s) => (s.id === 1 ? { ...s, name: "Ideas" } : s));

describe("StatusEditor", () => {
  it("keeps the last status of a category", () => {
    renderApp(<StatusEditor project={makeProject()} />);
    expect(screen.getByLabelText("Delete To do")).toHaveProperty("disabled", true);
    expect(screen.getByLabelText("Delete Review")).toHaveProperty("disabled", false);
  });

  it("saves the whole list, grouped by category, new statuses without an id", async () => {
    const calls = fakeApi({ "PUT /api/projects/1/statuses": () => makeProject({ version: 4 }) });
    renderApp(<StatusEditor project={makeProject()} />);
    addTo("Pending", "Waiting for customer");
    fireEvent.click(screen.getByLabelText("Move Review up"));
    save();
    await waitFor(() => expect(sent(calls)).toBeDefined());
    expect(sent(calls)!.version).toBe(3);
    expect(sent(calls)!.statuses.map((s) => [s.id, s.name, s.category])).toEqual([
      [1, "To do", "open"],
      [5, "Review", "in_progress"],
      [2, "In progress", "in_progress"],
      [3, "On hold", "pending"],
      [undefined, "Waiting for customer", "pending"],
      [4, "Done", "done"],
    ]);
  });

  it("changes a color from its dot", async () => {
    const calls = fakeApi({ "PUT /api/projects/1/statuses": () => makeProject({ version: 4 }) });
    renderApp(<StatusEditor project={makeProject()} />);
    const dot = screen.getByLabelText(/^Color of Review: /);
    fireEvent.click(dot);
    const menu = dot.closest("details")!;
    expect(menu.open).toBe(true);
    fireEvent.click(within(menu).getByRole("button", { name: "Pink" }));
    expect([menu.open, document.activeElement]).toEqual([false, dot]);
    expect(dot.getAttribute("aria-label")).toBe("Color of Review: Pink");
    save();
    await waitFor(() =>
      expect(sent(calls)?.statuses).toContainEqual(expect.objectContaining({ id: 5, color: "pink" })),
    );
  });

  it("refuses empty and duplicate names before sending", () => {
    const calls = fakeApi({});
    renderApp(<StatusEditor project={makeProject()} />);
    addTo("Done", "");
    save();
    expect(screen.getByRole("alert").textContent).toContain("needs a name");
    fireEvent.change(screen.getByDisplayValue(""), { target: { value: "review" } });
    save();
    expect(screen.getByRole("alert").textContent).toContain("unique");
    expect(calls).toEqual([]);
  });

  it("knows a name pasted with its accents as separate marks is a duplicate", () => {
    const calls = fakeApi({});
    renderApp(<StatusEditor project={makeProject()} />);
    addTo("Pending", "Chờ".normalize("NFC"));
    addTo("Pending", "chờ".normalize("NFD"));
    save();
    expect(screen.getByRole("alert").textContent).toContain("unique");
    expect(calls).toEqual([]);
  });

  it("says where the tasks of a deleted status go before saving", async () => {
    const calls = fakeApi({
      "GET /api/projects/1/statuses/usage": () => ({ "5": 3 }),
      "PUT /api/projects/1/statuses": () => makeProject({ version: 4 }),
    });
    renderApp(<StatusEditor project={makeProject()} />);
    fireEvent.click(screen.getByLabelText("Delete Review"));
    save();
    const dialog = await screen.findByRole("dialog");
    expect(dialog.textContent).toContain("3 tasks in Review will move to In progress.");
    expect(sent(calls)).toBeUndefined();
    fireEvent.click([...dialog.querySelectorAll("button")].find((b) => b.textContent === "Save statuses")!);
    await waitFor(() => expect(sent(calls)!.statuses.map((s) => s.name)).not.toContain("Review"));
  });

  it("explains a conflict with another edit", async () => {
    fakeApi({
      "PUT /api/projects/1/statuses": () => ({
        status: 409,
        body: { detail: "changed", code: "version_conflict", current: makeProject({ version: 4 }) },
      }),
    });
    renderApp(<StatusEditor project={makeProject()} />);
    addTo("Open", "Backlog");
    save();
    // A toast: in the project page, the editor starts again with the latest statuses.
    expect(await screen.findByText(CONFLICT_TEXT)).toBeTruthy();
  });

  it("keeps unsaved changes through a refetch, and follows one while nothing is edited", async () => {
    const calls = fakeApi({});
    const { client } = renderApp(<Live />, { data: [[keys.project(1), makeProject()]] });
    // A new name of the project, saved above: the statuses being edited stay.
    addTo("Open", "Backlog");
    await refetched(client, makeProject({ name: "Renamed", version: 4 }));
    expect(screen.getByDisplayValue("Backlog")).toBeTruthy();
    // Nothing edited: a list saved elsewhere is shown.
    fireEvent.click(screen.getByRole("button", { name: "Reset" }));
    await refetched(client, makeProject({ statuses: RENAMED, version: 5 }));
    expect(screen.getByDisplayValue("Ideas")).toBeTruthy();
    expect(calls).toEqual([]);
  });

  it("never saves over statuses changed elsewhere while it was edited: it loads them and says so", async () => {
    const calls = fakeApi({});
    const { client } = renderApp(<Live />, { data: [[keys.project(1), makeProject()]] });
    addTo("Open", "Backlog");
    await refetched(client, makeProject({ statuses: RENAMED, version: 4 }));
    // What was typed is still there until a save is tried.
    expect(screen.getByDisplayValue("Backlog")).toBeTruthy();
    save();
    expect(await screen.findByText(CONFLICT_TEXT)).toBeTruthy();
    expect(screen.getByDisplayValue("Ideas")).toBeTruthy();
    expect(screen.queryByDisplayValue("Backlog")).toBeNull();
    expect(sent(calls)).toBeUndefined();
  });

  it("nor over statuses changed elsewhere while it asked about the tasks of a deleted one", async () => {
    const calls = fakeApi({ "GET /api/projects/1/statuses/usage": () => ({ "5": 3 }) });
    const { client } = renderApp(<Live />, { data: [[keys.project(1), makeProject()]] });
    fireEvent.click(screen.getByLabelText("Delete Review"));
    save();
    const dialog = await screen.findByRole("dialog");
    await refetched(client, makeProject({ statuses: RENAMED, version: 4 }));
    fireEvent.click(within(dialog).getByRole("button", { name: "Save statuses" }));
    expect(await screen.findByText(CONFLICT_TEXT)).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(screen.getByDisplayValue("Ideas")).toBeTruthy();
    expect(screen.getByDisplayValue("Review")).toBeTruthy();
    expect(sent(calls)).toBeUndefined();
  });

  it("keeps the focus on a status moved to the end, and passes it on when one is deleted", async () => {
    renderApp(<StatusEditor project={makeProject()} />);
    const up = screen.getByLabelText("Move Review up");
    up.focus();
    fireEvent.click(up);
    expect(screen.getByLabelText("Move Review up").getAttribute("aria-disabled")).toBe("true");
    expect(document.activeElement).toBe(screen.getByLabelText("Move Review up"));
    fireEvent.click(screen.getByLabelText("Delete Review"));
    await waitFor(() => expect(document.activeElement?.getAttribute("aria-label")).toMatch(/^Name of status 1 in/));
  });
});
