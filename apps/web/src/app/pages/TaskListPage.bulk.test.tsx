import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { makeTask } from "../../features/tasks/testing";
import type { Task } from "../../features/tasks";
import { CONFLICT_TEXT } from "../../shared/api/errors";
import { fakeApi, renderApp } from "../../shared/test/render";
import { AllTasksPage, HomePage } from "./TaskListPage";

const STATS = {
  total: 3,
  open: 3,
  in_progress: 0,
  pending: 0,
  done: 0,
  missed: 0,
  skipped: 0,
  percent_done: 0,
  overdue: 0,
};

function open(page = <AllTasksPage />, extra: Parameters<typeof fakeApi>[0] = {}) {
  const tasks: Task[] = [
    makeTask({ id: 1, title: "Write the report", version: 3 }),
    makeTask({ id: 2, title: "Call the bank" }),
    makeTask({ id: 3, title: "Pay rent" }),
  ];
  const calls = fakeApi({
    "GET /api/projects": () => ({ body: [{ id: 7, name: "Home", color: "blue" }] }),
    "GET /api/stats": () => ({ body: STATS }),
    "GET /api/tasks": () => ({ body: tasks, total: tasks.length }),
    "POST /api/tasks/bulk": () => ({ body: [] }),
    "POST /api/tasks/bulk/trash": () => ({ body: [] }),
    "POST /api/tasks/bulk/restore": () => ({ body: [] }),
    ...extra,
  });
  renderApp(page, { route: "/", path: "/" });
  return calls;
}

async function select(...titles: string[]) {
  fireEvent.click(await screen.findByRole("button", { name: "Select" }));
  for (const title of titles) fireEvent.click(screen.getByRole("checkbox", { name: `Select "${title}"` }));
  // The bar's code loads when it is first needed.
  if (titles.length) await findBar();
}

// Its first import can take more than the default second while coverage is measured.
const findBar = () => screen.findByRole("toolbar", { name: "Selected tasks" }, { timeout: 4000 });

const bar = () => screen.getByRole("toolbar", { name: "Selected tasks" });
const posted = (calls: ReturnType<typeof fakeApi>, path: string) => calls.find((c) => c.path === path)?.body;

describe("TaskListPage, changing several tasks", () => {
  it("shows no selection boxes until Select is pressed", async () => {
    open();
    await screen.findByRole("list", { name: "Tasks" });
    expect(screen.queryByRole("checkbox", { name: /^Select/ })).toBeNull();
    await select();
    expect(screen.getAllByRole("checkbox", { name: /^Select "/ })).toHaveLength(3);
    expect(screen.queryByRole("toolbar")).toBeNull(); // nothing selected yet
  });

  it("sets the priority of the selected tasks, each with its version", async () => {
    const calls = open();
    await select("Write the report", "Pay rent");
    expect(within(bar()).getByText("2 selected")).toBeTruthy();
    fireEvent.change(within(bar()).getByRole("combobox", { name: "Set priority" }), { target: { value: "high" } });
    expect(posted(calls, "/api/tasks/bulk")).toBeUndefined(); // a choice is not a change: Apply sends it
    fireEvent.click(within(bar()).getByRole("button", { name: "Apply" }));
    await waitFor(() =>
      expect(posted(calls, "/api/tasks/bulk")).toEqual({
        tasks: [
          { id: 1, version: 3 },
          { id: 3, version: 1 },
        ],
        changes: { priority: "high" },
      }),
    );
    expect(await screen.findByText("Changed 2 tasks")).toBeTruthy();
  });

  it("selects all shown, and clears them", async () => {
    open();
    await select();
    fireEvent.click(screen.getByRole("checkbox", { name: "Select all shown" }));
    expect(within(await findBar()).getByText("3 selected")).toBeTruthy();
    fireEvent.click(within(bar()).getByRole("button", { name: "Clear selection" }));
    expect(screen.queryByRole("toolbar")).toBeNull();
  });

  it("stops selecting with Cancel or Escape, but not with Escape typed in a box", async () => {
    open();
    await select("Pay rent");
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("checkbox", { name: /^Select "/ })).toBeNull();
    expect(screen.queryByRole("toolbar")).toBeNull();

    await select("Pay rent");
    const search = screen.getByRole("combobox", { name: "Search tasks" });
    fireEvent.keyDown(search, { key: "Escape" });
    expect(screen.getAllByRole("checkbox", { name: /^Select "/ })).toHaveLength(3);
    fireEvent.keyDown(document.body, { key: "Escape" });
    expect(screen.queryByRole("checkbox", { name: /^Select "/ })).toBeNull();
    expect(screen.getByRole("button", { name: "Select" })).toBeTruthy();
  });

  it("selects a task from around its small box too, so a finger need not hit the box", async () => {
    open();
    await select();
    const box = screen.getByRole("checkbox", { name: 'Select "Pay rent"' });
    const around = box.parentElement;
    expect(around?.tagName).toBe("LABEL");
    if (around) fireEvent.click(around);
    expect(within(await findBar()).getByText("1 selected")).toBeTruthy();
  });

  it("x selects the task with the focus while selecting", async () => {
    open();
    await select();
    fireEvent.keyDown(document.body, { key: "j" });
    fireEvent.keyDown(document.activeElement ?? document.body, { key: "x" });
    expect(within(await findBar()).getByText("1 selected")).toBeTruthy();
    expect(screen.getByRole("checkbox", { name: 'Select "Write the report"' })).toHaveProperty("checked", true);
  });

  it("asks before moving the tasks to the trash, then offers to undo", async () => {
    const calls = open();
    await select("Call the bank", "Pay rent");
    fireEvent.click(within(bar()).getByRole("button", { name: "Move to trash" }));
    const dialog = screen.getByRole("dialog", { name: "Move 2 tasks to trash?" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(posted(calls, "/api/tasks/bulk/trash")).toBeUndefined();

    fireEvent.click(within(bar()).getByRole("button", { name: "Move to trash" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Move to trash" }));
    await waitFor(() =>
      expect(posted(calls, "/api/tasks/bulk/trash")).toEqual({
        tasks: [
          { id: 2, version: 1 },
          { id: 3, version: 1 },
        ],
      }),
    );
    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
    await waitFor(() => expect(posted(calls, "/api/tasks/bulk/restore")).toEqual({ ids: [2, 3] }));
  });

  it("clears the due dates when none is given", async () => {
    const calls = open();
    await select("Pay rent");
    fireEvent.click(within(bar()).getByRole("button", { name: "Due date…" }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Clear due dates" }));
    await waitFor(() => expect(posted(calls, "/api/tasks/bulk")).toMatchObject({ changes: { due: null } }));
  });

  it("adds and removes tags", async () => {
    const calls = open();
    await select("Pay rent");
    fireEvent.click(within(bar()).getByRole("button", { name: "Tags…" }));
    const dialog = screen.getByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Tags to add"), { target: { value: "Home, bills" } });
    fireEvent.change(within(dialog).getByLabelText("Tags to remove"), { target: { value: "later" } });
    fireEvent.click(within(dialog).getByRole("button", { name: "Change tags" }));
    await waitFor(() =>
      expect(posted(calls, "/api/tasks/bulk")).toMatchObject({
        changes: { add_tags: ["bills", "home"], remove_tags: ["later"] },
      }),
    );
  });

  it("says why nothing changed when a task changed in the meantime", async () => {
    open(<AllTasksPage />, {
      "POST /api/tasks/bulk": () => ({
        status: 409,
        body: { detail: "Task 1 was changed by someone else", code: "version_conflict", current: {} },
      }),
    });
    await select("Write the report");
    fireEvent.change(within(bar()).getByRole("combobox", { name: "Set status" }), { target: { value: "done" } });
    fireEvent.click(within(bar()).getByRole("button", { name: "Apply" }));
    expect(await screen.findByText(CONFLICT_TEXT)).toBeTruthy();
    expect(screen.queryByText("Changed 1 task")).toBeNull();
    // Still selected: once the list is loaded again, trying again sends the new versions.
    expect(within(bar()).getByText("1 selected")).toBeTruthy();
  });

  it("files tasks of Home in a project", async () => {
    const calls = open(<HomePage />);
    await select("Pay rent");
    fireEvent.change(await within(bar()).findByRole("combobox", { name: "Move to project" }), {
      target: { value: "7" },
    });
    fireEvent.click(within(bar()).getByRole("button", { name: "Apply" }));
    await waitFor(() => expect(posted(calls, "/api/tasks/bulk")).toMatchObject({ changes: { project_id: 7 } }));
  });

  it("sends the choices made together in one change, and forgets them once saved", async () => {
    const calls = open();
    await select("Write the report");
    expect(within(bar()).queryByRole("button", { name: "Apply" })).toBeNull();
    fireEvent.change(within(bar()).getByRole("combobox", { name: "Set status" }), { target: { value: "in_progress" } });
    fireEvent.change(within(bar()).getByRole("combobox", { name: "Set priority" }), { target: { value: "low" } });
    fireEvent.click(within(bar()).getByRole("button", { name: "Apply" }));
    await waitFor(() =>
      expect(posted(calls, "/api/tasks/bulk")).toMatchObject({ changes: { status: "in_progress", priority: "low" } }),
    );
    await waitFor(() =>
      expect(within(bar()).getByRole<HTMLSelectElement>("combobox", { name: "Set status" }).value).toBe(""),
    );
    expect(within(bar()).queryByRole("button", { name: "Apply" })).toBeNull();
  });

  it("forgets the choices on Reset, without changing anything", async () => {
    const calls = open();
    await select("Write the report");
    fireEvent.change(within(bar()).getByRole("combobox", { name: "Set priority" }), { target: { value: "low" } });
    fireEvent.click(within(bar()).getByRole("button", { name: "Reset" }));
    expect(within(bar()).getByRole<HTMLSelectElement>("combobox", { name: "Set priority" }).value).toBe("");
    expect(posted(calls, "/api/tasks/bulk")).toBeUndefined();
  });
});
