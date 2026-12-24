import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { makeTask } from "../../features/tasks/testing";
import type { Task } from "../../features/tasks";
import { fakeApi, renderApp } from "../../shared/test/render";
import { AllTasksPage } from "./TaskListPage";

/** The board of all tasks: a column per category, each asking for its own tasks. */
function open() {
  const tasks: Task[] = [
    makeTask({ id: 1, title: "Plan", version: 4 }),
    makeTask({ id: 2, title: "Draft" }),
    makeTask({ id: 3, title: "Review", status: "in_progress" }),
  ];
  const calls = fakeApi({
    "GET /api/projects": () => ({ body: [] }),
    "GET /api/tasks": ({ search }) => {
      const items = tasks.filter((t) => t.status === search.get("status"));
      return { body: items, total: items.length };
    },
    "PATCH /api/tasks/2": ({ body }) => ({ body: { ...tasks[1], ...(body as object), version: 2 } }),
    "POST /api/tasks/bulk": () => ({ body: [] }),
  });
  renderApp(<AllTasksPage />, { route: "/?view=board", path: "/" });
  return calls;
}

const press = (key: string) => fireEvent.keyDown(document.activeElement ?? document.body, { key });
const focused = () => document.activeElement?.textContent;

describe("TaskListPage board keys and selection", () => {
  it("loads the tasks of its columns, not those of the list it does not show", async () => {
    const calls = open();
    await screen.findByRole("link", { name: "Review" });
    const asked = calls.filter((c) => c.path === "/api/tasks").map((c) => c.search.get("status"));
    expect(asked.sort()).toEqual(["done", "in_progress", "open", "pending"]);
  });

  it("j and k move down and up a column, h and l between columns", async () => {
    open();
    await screen.findByRole("link", { name: "Review" });
    press("j");
    expect(focused()).toBe("Plan");
    press("j");
    expect(focused()).toBe("Draft");
    press("l");
    expect(focused()).toBe("Review"); // the last card of a shorter column
    press("h");
    expect(focused()).toBe("Plan");
    press("h"); // no column before the first
    expect(focused()).toBe("Plan");
  });

  it("x marks the card with the focus done, with its version", async () => {
    const calls = open();
    await screen.findByRole("link", { name: "Draft" });
    press("j");
    press("j");
    press("x");
    await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ status: "done", version: 1 }));
  });

  it("selects cards from several columns and changes them at once", async () => {
    const calls = open();
    fireEvent.click(await screen.findByRole("button", { name: "Select" }));
    fireEvent.click(await screen.findByRole("checkbox", { name: 'Select "Plan"' }));
    fireEvent.click(screen.getByRole("checkbox", { name: 'Select "Review"' }));
    const bar = await screen.findByRole("toolbar", { name: "Selected tasks" }, { timeout: 4000 });
    expect(within(bar).getByText("2 selected")).toBeTruthy();
    fireEvent.change(within(bar).getByRole("combobox", { name: "Set priority" }), { target: { value: "low" } });
    fireEvent.click(within(bar).getByRole("button", { name: "Apply" }));
    await waitFor(() =>
      expect(calls.find((c) => c.path === "/api/tasks/bulk")?.body).toEqual({
        tasks: [
          { id: 1, version: 4 },
          { id: 3, version: 1 },
        ],
        changes: { priority: "low" },
      }),
    );
  });

  it("x selects the card with the focus while selecting", async () => {
    open();
    fireEvent.click(await screen.findByRole("button", { name: "Select" }));
    await screen.findByRole("checkbox", { name: 'Select "Review"' });
    press("j");
    press("l");
    press("x");
    expect(screen.getByRole("checkbox", { name: 'Select "Review"' })).toHaveProperty("checked", true);
  });
});
