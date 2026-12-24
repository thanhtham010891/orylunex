import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { type Call, fakeApi, renderApp } from "../../../shared/test/render";
import { makeTask } from "../testing";
import type { Task, TaskInput } from "../types";
import { TaskViews } from "./TaskViews";

/** A server that keeps what is created; `wait` holds each creation until it resolves. */
interface Shown {
  project?: number | "none" | "all";
  wait?: () => Promise<void>;
}
function show(route = "/", { project = "none", wait = () => Promise.resolve() }: Shown = {}) {
  const tasks: Task[] = [];
  const calls = fakeApi({
    "GET /api/tags": () => [{ name: "bug", tasks: 3 }],
    "GET /api/actors": () => [
      { id: 1, name: "alice", kind: "human", disabled: false },
      { id: 4, name: "dev-bot", kind: "agent" },
    ],
    "GET /api/tasks": ({ search }) => {
      const priority = search.get("priority");
      const body = tasks.filter((t) => !priority || t.priority === priority).reverse();
      return { body, total: body.length };
    },
    "POST /api/tasks": ({ body }) => {
      const { title, priority } = body as TaskInput;
      if (title === "refused") return { status: 422, body: { detail: "no" } };
      const task = makeTask({ id: tasks.length + 10, title, priority });
      tasks.push(task);
      return { status: 201, body: task };
    },
  });
  const answer = globalThis.fetch;
  globalThis.fetch = async (input, init) => {
    if (init?.method === "POST") await wait();
    return answer(input, init);
  };
  renderApp(
    <TaskViews project={project === "all" ? undefined : project} newTaskHref="/tasks/new" where=" in Home" me={1} />,
    { route, path: "/" },
  );
  return calls;
}
const line = () => screen.getByRole<HTMLInputElement>("combobox", { name: "Add a task" });
const write = (value: string) => {
  line().focus();
  fireEvent.change(line(), { target: { value, selectionStart: value.length } });
};
const enter = (init = {}) => fireEvent.keyDown(line(), { key: "Enter", ...init });
const created = (calls: Call[]) => calls.filter((c) => c.method === "POST").map((c) => c.body as TaskInput);

describe("the line that adds a task", () => {
  it("asks for the tags once it is written in, not with every page and every change", async () => {
    const calls = show("/", { project: 3 });
    expect(await screen.findByText("No tasks in Home yet")).toBeTruthy();
    expect(calls.filter((c) => c.path === "/api/tags")).toEqual([]);
    write("Fix #b");
    expect(await screen.findByRole("option", { name: /bug/ })).toBeTruthy();
  });

  it("adds one task after the other to an empty list, and keeps the focus", async () => {
    const calls = show("/", { project: 3 });
    expect(await screen.findByText("No tasks in Home yet")).toBeTruthy();
    // The line is there for that.
    expect(screen.queryByRole("link", { name: "Create task" })).toBeNull();
    write("Fix the login #bug !high @me");
    enter();
    expect(await screen.findByRole("link", { name: "Fix the login" })).toBeTruthy();
    expect(line().value).toBe("");
    expect(document.activeElement).toBe(line());
    write("Call the bank");
    enter();
    expect(await screen.findByRole("link", { name: "Call the bank" })).toBeTruthy();
    expect(created(calls)).toEqual([
      expect.objectContaining({
        title: "Fix the login",
        tags: ["bug"],
        priority: "high",
        assignee_id: 1,
        project_id: 3,
      }),
      expect.objectContaining({ title: "Call the bank", tags: [], priority: "medium", assignee_id: null }),
    ]);
    // One toast at a time.
    expect(screen.getAllByText("Task created")).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Open" }));
    expect(screen.getByTestId("landed").textContent).toBe("/tasks/11");
  });

  it("creates once for two quick Enters, and keeps what is written meanwhile", async () => {
    let go: () => void = () => undefined;
    let waits = false;
    const calls = show("/", {
      wait: () =>
        new Promise((resolve) => {
          go = resolve;
          waits = true;
        }),
    });
    write("One");
    enter();
    enter();
    await waitFor(() => expect(waits).toBe(true));
    write("One Two");
    go();
    await waitFor(() => expect(line().value).toBe("Two"));
    expect(created(calls)).toHaveLength(1);
  });

  it("takes no Enter that ends a composition, nor an empty line; Escape empties it", async () => {
    const calls = show();
    write("Gọi");
    enter({ isComposing: true });
    enter({ keyCode: 229 });
    expect(line().value).toBe("Gọi");
    fireEvent.keyDown(line(), { key: "Escape" });
    expect(line().value).toBe("");
    enter();
    await screen.findByText("No tasks in Home yet");
    expect(created(calls)).toEqual([]);
  });

  it("completes a word first", async () => {
    show();
    write("Fix #b");
    expect((await screen.findByRole("option", { name: /#bug/ })).textContent).toContain("3 tasks");
    enter();
    expect(line().value).toBe("Fix #bug ");
  });

  it("says when the filters hide the new task, and only then", async () => {
    show("/?priority=high");
    write("Low one !low");
    enter();
    expect(await screen.findByText("Task created, hidden by the filters")).toBeTruthy();
    write("High one !high");
    enter();
    expect(await screen.findByText("Task created")).toBeTruthy();
    expect(screen.queryByText(/hidden/)).toBeNull();
  });

  it("keeps the text and says why when it is refused, by the server or before", async () => {
    const calls = show();
    write("refused");
    enter();
    expect((await screen.findByRole("alert")).textContent).toBeTruthy();
    expect(line().value).toBe("refused");
    write("#bug ");
    enter();
    expect(await screen.findByText("Write a title too.")).toBeTruthy();
    write("x".repeat(101));
    enter();
    expect(await screen.findByText(/remove 1\./)).toBeTruthy();
    expect(created(calls)).toHaveLength(1);
    write("Fine");
    enter();
    await waitFor(() => expect(line().value).toBe(""));
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("is on the first Open column of the board, whatever status the list was filtered by", async () => {
    show("/?view=board&status=done");
    const column = await screen.findByRole("region", { name: "Open" }, { timeout: 4000 });
    expect(column.contains(line())).toBe(true);
    write("On the board");
    enter();
    expect(await screen.findByText("Task created")).toBeTruthy();
  });

  it("hides while tasks are selected, and is not in the list of every project", async () => {
    show();
    write("First");
    enter();
    await screen.findByRole("link", { name: "First" });
    fireEvent.click(screen.getByRole("button", { name: "Select" }));
    expect(screen.queryByRole("combobox", { name: "Add a task" })).toBeNull();
  });

  it("is not in the list of all tasks, which says no project", async () => {
    show("/", { project: "all" });
    expect(await screen.findByRole("link", { name: "Create task" })).toBeTruthy();
    expect(screen.queryByRole("combobox", { name: "Add a task" })).toBeNull();
  });
});
