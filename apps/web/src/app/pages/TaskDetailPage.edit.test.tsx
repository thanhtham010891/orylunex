import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { Link } from "react-router";
import { describe, expect, it } from "vitest";
import { makeTask } from "../../features/tasks/testing";
import { keys } from "../../shared/api/keys";
import { fakeApi, renderApp, type Routes } from "../../shared/test/render";
import { TaskDetailPage } from "./TaskDetailPage";

const quiet = {
  "GET /api/projects": () => ({ body: [] }),
  "GET /api/tasks/3/history": () => ({ body: [], total: 0 }),
  "GET /api/tasks/3/dependencies": () => ({ body: { blocked_by: [], blocking: [] } }),
  "GET /api/tasks/3/attachments": () => ({ body: [] }),
};

function open(fields = {}, beside: ReactNode = null) {
  let stored = makeTask({ id: 3, title: "Write the report", description: "Two pages.", version: 2, ...fields });
  const routes: Routes = {
    ...quiet,
    "GET /api/tasks/3": () => ({ body: stored }),
    "PATCH /api/tasks/3": ({ body }) => {
      const { version, ...data } = body as { version: number };
      if (version !== stored.version)
        return { status: 409, body: { detail: "changed", code: "version_conflict", current: stored } };
      stored = { ...stored, ...data, version: stored.version + 1 };
      return { body: stored };
    },
  };
  const calls = fakeApi(routes);
  const { client } = renderApp(
    <>
      {beside}
      <TaskDetailPage />
    </>,
    { route: "/tasks/3", path: "/tasks/:taskId" },
  );
  return {
    calls,
    routes,
    client,
    patches: () => calls.filter((c) => c.method === "PATCH").map((c) => c.body),
    /** Someone else saves a change. */
    changeElsewhere: (data: object) => {
      stored = { ...stored, ...data, version: stored.version + 1 };
    },
  };
}

describe("TaskDetailPage: the title and the description in place", () => {
  it("renames the task in place with Enter", async () => {
    const { patches } = open();
    fireEvent.click(await screen.findByRole("button", { name: "Edit title" }));
    const input = screen.getByRole("textbox", { name: "Title" });
    fireEvent.change(input, { target: { value: "  Write the summary " } });
    fireEvent.keyDown(input, { key: "Enter" });
    fireEvent.submit(input);
    expect(await screen.findByText("Title saved")).toBeTruthy();
    expect(patches()).toEqual([{ title: "Write the summary", version: 2 }]);
    expect(await screen.findByRole("heading", { name: "Write the summary" })).toBeTruthy();
  });

  it("refuses an empty title, and Escape leaves it as it was", async () => {
    const { patches } = open();
    fireEvent.click(await screen.findByRole("button", { name: "Edit title" }));
    const input = screen.getByRole("textbox", { name: "Title" });
    fireEvent.change(input, { target: { value: "   " } });
    fireEvent.submit(input);
    expect(screen.getByText("Title is required.")).toBeTruthy();
    fireEvent.keyDown(input, { key: "Escape" });
    expect(screen.getByRole("heading", { name: "Write the report" })).toBeTruthy();
    expect(patches()).toEqual([]);
  });

  it("saves the description with Ctrl+Enter", async () => {
    const { patches } = open();
    fireEvent.click(await screen.findByRole("button", { name: "Edit description" }));
    const box = screen.getByRole("combobox", { name: "Description" });
    fireEvent.change(box, { target: { value: "Three pages.\nWith a chart." } });
    fireEvent.keyDown(box, { key: "Enter", ctrlKey: true });
    expect(await screen.findByText("Description saved")).toBeTruthy();
    expect(patches()).toEqual([{ description: "Three pages.\nWith a chart.", version: 2 }]);
  });

  it("waits for a file dropped on the description before it saves", async () => {
    const { patches, routes } = open();
    const file = { id: 5, task_id: 3, filename: "a.txt", content_type: "text/plain", size: 1, sha256: "" };
    routes["POST /api/tasks/3/attachments"] = () => ({ status: 201, body: { ...file, created_at: "2026-12-01" } });
    fireEvent.click(await screen.findByRole("button", { name: "Edit description" }));
    const box = screen.getByRole<HTMLTextAreaElement>("combobox", { name: "Description" });
    box.setSelectionRange(10, 10);
    const files = [new File(["x"], "a.txt", { type: "text/plain" })];
    fireEvent.drop(box, { dataTransfer: { files, types: ["Files"] } });
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Save" }).disabled).toBe(true);
    fireEvent.keyDown(box, { key: "Enter", ctrlKey: true });
    await waitFor(() => expect(box.value).toBe("Two pages. [a.txt](attachment:5) "));
    expect(patches()).toEqual([]);
    fireEvent.keyDown(box, { key: "Enter", ctrlKey: true });
    expect(await screen.findByText("Description saved")).toBeTruthy();
    expect(patches()).toEqual([{ description: "Two pages. [a.txt](attachment:5) ", version: 2 }]);
  });

  it("never cuts a long description: it says how much to remove and saves nothing", async () => {
    const { patches } = open();
    fireEvent.click(await screen.findByRole("button", { name: "Edit description" }));
    const box = screen.getByRole("combobox", { name: "Description" });
    // A browser cuts pasted text at maxlength without a word.
    expect(box.hasAttribute("maxlength")).toBe(false);
    fireEvent.change(box, { target: { value: "x".repeat(50_002) } });
    fireEvent.keyDown(box, { key: "Enter", ctrlKey: true });
    expect(await screen.findByText("At most 50,000 characters: remove 2.")).toBeTruthy();
    expect(box.getAttribute("aria-invalid")).toBe("true");
    expect(patches()).toEqual([]);
  });

  it("offers to add a description when there is none", async () => {
    open({ description: "" });
    fireEvent.click(await screen.findByRole("button", { name: "No description. Add one…" }));
    expect(screen.getByRole("combobox", { name: "Description" })).toBeTruthy();
  });

  it("keeps the text typed when someone else changed the task, and shows theirs", async () => {
    const { calls, patches, changeElsewhere } = open();
    fireEvent.click(await screen.findByRole("button", { name: "Edit description" }));
    const box = screen.getByRole("combobox", { name: "Description" });
    fireEvent.change(box, { target: { value: "Mine." } });
    changeElsewhere({ description: "Theirs." });
    fireEvent.keyDown(box, { key: "Enter", metaKey: true });

    const alert = await screen.findByRole("alert");
    expect(alert.textContent).toContain("Theirs: Theirs.");
    expect(screen.getByRole<HTMLTextAreaElement>("combobox", { name: "Description" }).value).toBe("Mine.");
    // The page reloads the task: saving again is based on its new version, knowingly.
    await waitFor(() => expect(calls.filter((c) => c.method === "GET" && c.path === "/api/tasks/3").length).toBe(2));
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Description saved")).toBeTruthy();
    expect(patches()).toEqual([
      { description: "Mine.", version: 2 },
      { description: "Mine.", version: 3 },
    ]);
  });

  it("refuses to save over a change refetched while the editor was open", async () => {
    const { calls, client, patches, changeElsewhere } = open();
    fireEvent.click(await screen.findByRole("button", { name: "Edit description" }));
    const box = screen.getByRole("combobox", { name: "Description" });
    fireEvent.change(box, { target: { value: "Mine." } });
    // Someone else saves, and the page refetches the task behind the editor (as when the tab regains focus).
    changeElsewhere({ description: "Theirs." });
    await act(() => client.invalidateQueries());
    await waitFor(() => expect(calls.filter((c) => c.method === "GET" && c.path === "/api/tasks/3").length).toBe(2));
    fireEvent.keyDown(box, { key: "Enter", ctrlKey: true });

    expect((await screen.findByRole("alert")).textContent).toContain("Theirs: Theirs.");
    expect(patches()).toEqual([{ description: "Mine.", version: 2 }]);
  });

  /** Tasks 3 and 4, with a link from one to the other; both are loaded already. */
  async function openTwo() {
    const second = makeTask({ id: 4, title: "Pay the bill", description: "By Friday.", version: 2 });
    const { calls, routes, client } = open({}, <Link to="/tasks/4">To 4</Link>);
    routes["GET /api/tasks/4"] = () => ({ body: second });
    routes["GET /api/tasks/4/history"] = () => ({ body: [], total: 0 });
    routes["GET /api/tasks/4/dependencies"] = () => ({ body: { blocked_by: [], blocking: [] } });
    routes["GET /api/tasks/4/attachments"] = () => ({ body: [] });
    await screen.findByRole("button", { name: "Edit description" });
    client.setQueryData(keys.task(4), second);
    return { calls, routes };
  }

  it("closes the editor on the way to another task, whose text it would replace", async () => {
    await openTwo();
    fireEvent.click(screen.getByRole("button", { name: "Edit description" }));
    fireEvent.change(screen.getByRole("combobox", { name: "Description" }), { target: { value: "Of task 3" } });
    fireEvent.click(screen.getByRole("link", { name: "To 4" }));
    fireEvent.click(screen.getByRole("button", { name: "Leave" }));
    expect(await screen.findByRole("heading", { name: "Pay the bill" })).toBeTruthy();
    expect(screen.queryByRole("combobox", { name: "Description" })).toBeNull();
    expect(screen.getByText("By Friday.")).toBeTruthy();
  });

  it("attaches files to the task they were dropped on, when another one is opened meanwhile", async () => {
    const { calls, routes } = await openTwo();
    let id = 50;
    routes["POST /api/tasks/3/attachments"] = () => ({
      status: 201,
      body: {
        id: ++id,
        task_id: 3,
        filename: "f.txt",
        content_type: "text/plain",
        size: 1,
        sha256: "",
        created_at: "",
      },
    });
    const box = screen.getByRole("combobox", { name: "Comment" });
    const files = ["f1.txt", "f2.txt"].map((name) => new File(["x"], name, { type: "text/plain" }));
    fireEvent.drop(box, { dataTransfer: { files, types: ["Files"] } });
    fireEvent.click(screen.getByRole("link", { name: "To 4" }));
    const posts = () => calls.filter((c) => c.method === "POST").map((c) => c.path);
    await waitFor(() => expect(posts()).toEqual(["/api/tasks/3/attachments", "/api/tasks/3/attachments"]));
    expect(await screen.findByRole("heading", { name: "Pay the bill" })).toBeTruthy();
    expect(screen.getByRole<HTMLTextAreaElement>("combobox", { name: "Comment" }).value).toBe("");
  });

  it("saves without a conflict when something else of the task changed meanwhile", async () => {
    const { patches, changeElsewhere } = open();
    fireEvent.click(await screen.findByRole("button", { name: "Edit description" }));
    const box = screen.getByRole("combobox", { name: "Description" });
    fireEvent.change(box, { target: { value: "Three pages." } });
    changeElsewhere({ priority: "high" });
    fireEvent.keyDown(box, { key: "Enter", ctrlKey: true });
    expect(await screen.findByText("Description saved")).toBeTruthy();
    expect(screen.queryByRole("alert")).toBeNull();
    expect(patches()).toEqual([
      { description: "Three pages.", version: 2 },
      { description: "Three pages.", version: 3 },
    ]);
  });

  it("gives the focus back to the button that opened the editor", async () => {
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Edit description" }));
    fireEvent.keyDown(screen.getByRole("combobox", { name: "Description" }), { key: "Escape" });
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Edit description" }));
    fireEvent.click(screen.getByRole("button", { name: "Edit title" }));
    fireEvent.keyDown(screen.getByRole("textbox", { name: "Title" }), { key: "Escape" });
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Edit title" }));
  });

  it("asks before Escape drops a description that was changed, and leaves alone a word being composed", async () => {
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Edit description" }));
    const box = screen.getByRole<HTMLTextAreaElement>("combobox", { name: "Description" });
    fireEvent.keyDown(box, { key: "Escape", isComposing: true });
    fireEvent.change(box, { target: { value: "Long work" } });
    fireEvent.keyDown(box, { key: "Escape" });
    fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
    expect(box.value).toBe("Long work");
    fireEvent.keyDown(box, { key: "Escape" });
    fireEvent.click(screen.getByRole("button", { name: "Discard" }));
    expect(screen.queryByRole("combobox", { name: "Description" })).toBeNull();
    expect(screen.getByText("Two pages.")).toBeTruthy();
  });
});
