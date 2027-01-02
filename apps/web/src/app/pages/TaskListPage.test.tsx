import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { makeTask } from "../../features/tasks/testing";
import { fakeApi, renderApp } from "../../shared/test/render";
import { makeProject } from "../../features/projects/testing";
import { AllTasksPage, ProjectPage } from "./TaskListPage";

const STATS = {
  total: 2,
  open: 2,
  in_progress: 0,
  pending: 0,
  done: 0,
  missed: 0,
  skipped: 0,
  percent_done: 0,
  overdue: 0,
};

describe("TaskListPage", () => {
  it("asks before moving a task of the list to the trash", async () => {
    const calls = fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "GET /api/stats": () => ({ body: STATS }),
      "GET /api/tasks": () => ({ body: [makeTask({ id: 1, title: "Write the report", version: 4 })], total: 1 }),
      "DELETE /api/tasks/1": () => ({ body: makeTask({ id: 1, title: "Write the report" }) }),
    });
    renderApp(<AllTasksPage />);
    const list = await screen.findByRole("list", { name: "Tasks" });
    fireEvent.click(within(list).getByRole("button", { name: 'Delete "Write the report"' }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel" }));
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);
    expect(screen.queryByRole("dialog")).toBeNull();

    fireEvent.click(within(list).getByRole("button", { name: 'Delete "Write the report"' }));
    fireEvent.click(screen.getByRole("button", { name: "Move to trash" }));
    expect(await screen.findByText('"Write the report" moved to trash')).toBeTruthy();
    expect(screen.getByRole("button", { name: "Undo" })).toBeTruthy();
    // The version shown is sent: a task changed elsewhere meanwhile is not trashed (409).
    expect(calls.find((c) => c.method === "DELETE")?.search.get("version")).toBe("4");
  });

  it("lists the tasks and marks one as done", async () => {
    const calls = fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "GET /api/stats": () => ({ body: STATS }),
      "GET /api/tasks": () => ({
        body: [makeTask({ id: 1, title: "Write the report" }), makeTask({ id: 2, title: "Call the bank" })],
        total: 2,
      }),
      "PATCH /api/tasks/1": ({ body }) => ({
        body: makeTask({ id: 1, title: "Write the report", ...(body as object), version: 2 }),
      }),
    });
    renderApp(<AllTasksPage />);
    const list = await screen.findByRole("list", { name: "Tasks" });
    expect(
      within(list)
        .getAllByRole("listitem")
        .map((li) => li.getAttribute("data-id")),
    ).toEqual(["1", "2"]);
    fireEvent.click(within(list).getByRole("button", { name: 'Mark "Write the report" as done' }));
    await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ status: "done", version: 1 }));
  });

  it("says a closed task's status in a row, as for a task in progress", async () => {
    fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "GET /api/stats": () => ({ body: STATS }),
      "GET /api/tasks": () => ({
        body: [
          makeTask({ id: 1, title: "Write the report", status: "done" }),
          makeTask({ id: 2, title: "Call the bank" }),
        ],
        total: 2,
      }),
    });
    renderApp(<AllTasksPage />);
    const list = await screen.findByRole("list", { name: "Tasks" });
    const row = (title: string) => within(within(list).getByText(title).closest("li") as HTMLElement);
    // Beside the title and, for a phone, among the other chips; the styles display one of them.
    expect(row("Write the report").getAllByText("Done")).toHaveLength(2);
    expect(row("Call the bank").queryByText("Open")).toBeNull(); // the usual state goes without saying
  });

  it("sends one change when the box is clicked again before the first is saved", async () => {
    const calls = fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "GET /api/stats": () => ({ body: STATS }),
      "GET /api/tasks": () => ({ body: [makeTask({ id: 1, title: "Write the report" })], total: 1 }),
      "PATCH /api/tasks/1": ({ body }) => ({
        body: makeTask({ id: 1, title: "Write the report", ...(body as object), version: 2 }),
      }),
    });
    renderApp(<AllTasksPage />);
    const box = within(await screen.findByRole("list", { name: "Tasks" })).getByRole("button", {
      name: 'Mark "Write the report" as done',
    });
    fireEvent.click(box);
    fireEvent.click(box);
    expect(await screen.findAllByText("Marked as done")).toHaveLength(1);
    expect(calls.filter((c) => c.method === "PATCH")).toHaveLength(1);
  });

  it("searches through the API", async () => {
    const calls = fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "GET /api/stats": () => ({ body: STATS }),
      "GET /api/tasks": () => ({ body: [], total: 0 }),
    });
    renderApp(<AllTasksPage />);
    const box = await screen.findByRole("combobox", { name: "Search tasks" });
    fireEvent.change(box, { target: { value: "report" } });
    // Nothing is asked while typing: Enter applies the search.
    expect(screen.getByTitle("Press Enter to search")).toBeTruthy();
    expect(calls.some((c) => c.search.get("q") === "report")).toBe(false);
    fireEvent.keyDown(box, { key: "Enter" });
    await waitFor(() =>
      expect(calls.some((c) => c.path === "/api/tasks" && c.search.get("q") === "report")).toBe(true),
    );
    expect(screen.queryByTitle("Press Enter to search")).toBeNull();
  });

  it("opens the task whose number is searched", async () => {
    fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "GET /api/stats": () => ({ body: STATS }),
      "GET /api/tasks": () => ({ body: [], total: 0 }),
    });
    renderApp(<AllTasksPage />, { route: "/tasks", path: "/tasks" });
    const box = await screen.findByRole("combobox", { name: "Search tasks" });
    fireEvent.change(box, { target: { value: "#12" } });
    fireEvent.keyDown(box, { key: "Enter" });
    expect((await screen.findByTestId("landed")).textContent).toBe("/tasks/12");
  });

  it("never sends more words than the server searches, and says how many to remove", async () => {
    const calls = fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "GET /api/stats": () => ({ body: STATS }),
      "GET /api/tasks": () => ({ body: [], total: 0 }),
    });
    renderApp(<AllTasksPage />);
    const box = await screen.findByRole("combobox", { name: "Search tasks" });
    // Filters are not words: only the 101 characters of text count.
    fireEvent.change(box, { target: { value: `#bug !high ${"x".repeat(101)}` } });
    expect(screen.getByText("At most 100 characters: remove 1.")).toBeTruthy();
    expect(box.getAttribute("aria-invalid")).toBe("true");
    fireEvent.keyDown(box, { key: "Enter" });
    expect(calls.some((c) => c.path === "/api/tasks" && c.search.has("q"))).toBe(false);
    fireEvent.change(box, { target: { value: `#bug !high ${"x".repeat(100)}` } });
    expect(screen.queryByText(/At most 100 characters/)).toBeNull();
    fireEvent.keyDown(box, { key: "Enter" });
    await waitFor(() => expect(calls.some((c) => c.search.get("q") === "x".repeat(100))).toBe(true));
  });

  it("shows no statistics above a list, only how many tasks are late", async () => {
    fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "GET /api/stats": () => ({ body: { ...STATS, overdue: 3 } }),
      "GET /api/tasks": () => ({ body: [makeTask({ id: 7, title: "Late" })], total: 1 }),
    });
    renderApp(<AllTasksPage />, { route: "/tasks" });
    expect((await screen.findByRole("link", { name: "3 overdue" })).getAttribute("href")).toBe("/tasks?overdue=true");
    expect(screen.queryByRole("region", { name: "Statistics" })).toBeNull();
  });

  it("opens the overdue tasks in the view shown", async () => {
    fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "GET /api/stats": () => ({ body: { ...STATS, overdue: 3 } }),
      "GET /api/tasks": () => ({ body: [], total: 0 }),
    });
    renderApp(<AllTasksPage />, { route: "/tasks?view=calendar" });
    expect((await screen.findByRole("link", { name: "3 overdue" })).getAttribute("href")).toBe(
      "/tasks?view=calendar&overdue=true",
    );
  });

  it("names the order once, in its menu, not again above the list", async () => {
    fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "GET /api/stats": () => ({ body: STATS }),
      "GET /api/tasks": () => ({ body: [makeTask({ id: 7, title: "One" })], total: 1 }),
    });
    renderApp(<AllTasksPage />, { route: "/tasks" });
    expect(await screen.findByText("1 task")).toBeTruthy();
    expect(screen.getAllByText("Smart order")).toHaveLength(1);
  });

  it("leaves changing and deleting a project to its own page: its list adds tasks", async () => {
    fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "GET /api/projects/3": () => ({ body: makeProject({ id: 3, name: "Website" }) }),
      "GET /api/stats": () => ({ body: STATS }),
      "GET /api/tasks": () => ({ body: [], total: 0 }),
    });
    renderApp(<ProjectPage />, { route: "/projects/3/tasks", path: "/projects/:projectId/tasks" });
    expect(await screen.findByRole("heading", { name: "Tasks", level: 1 })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Website" })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Add task" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Edit project" })).toBeNull();
    expect(screen.queryByRole("button", { name: "Delete" })).toBeNull();
  });

  it("opens the overdue tasks from the number of them, without the search typed before", async () => {
    const calls = fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "GET /api/stats": () => ({ body: { ...STATS, overdue: 1 } }),
      "GET /api/tasks": ({ search }) => ({
        body: search.get("overdue") ? [makeTask({ id: 7, title: "Late", overdue: true, due: "2026-01-01" })] : [],
        total: search.get("overdue") ? 1 : 0,
      }),
    });
    renderApp(<AllTasksPage />, { route: "/?q=report&priority=high" });
    expect(await screen.findByDisplayValue("!high report")).toBeTruthy();
    fireEvent.click(await screen.findByRole("link", { name: "1 overdue" }));
    expect(await screen.findByRole("link", { name: "Late" })).toBeTruthy();
    const last = calls.filter((c) => c.path === "/api/tasks").at(-1);
    expect(Object.fromEntries(last?.search ?? [])).toMatchObject({ overdue: "true", status: "all" });
    expect(last?.search.has("q") || last?.search.has("priority")).toBe(false);
    // The same filter is written in the search box, where it can be taken off.
    expect(screen.getByRole<HTMLInputElement>("combobox", { name: "Search tasks" }).value).toBe("is:overdue");
    fireEvent.click(screen.getByRole("button", { name: "Clear the search" }));
    expect(await screen.findByText("No tasks yet")).toBeTruthy();
  });

  it("shows the tasks of a tag clicked in a row, until the filter is taken off", async () => {
    const tagged = makeTask({ id: 1, title: "Call the bank", tags: ["urgent", "home"] });
    const calls = fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "GET /api/stats": () => ({ body: STATS }),
      "GET /api/tasks": ({ search }) =>
        search.get("tag") === "urgent"
          ? { body: [tagged], total: 1 }
          : { body: [tagged, makeTask({ id: 2, title: "Untagged" })], total: 2 },
    });
    renderApp(<AllTasksPage />);
    fireEvent.click(await screen.findByRole("link", { name: "Tasks tagged urgent" }));
    await waitFor(() => expect(screen.queryByRole("link", { name: "Untagged" })).toBeNull());
    const last = () => calls.filter((c) => c.path === "/api/tasks").at(-1);
    expect(last()?.search.getAll("tag")).toEqual(["urgent"]);
    // Written in the search box, where it can be taken off.
    const box = screen.getByRole<HTMLInputElement>("combobox", { name: "Search tasks" });
    expect(box.value).toBe("#urgent");
    // A second tag adds to the first: the tasks must have both.
    fireEvent.click(screen.getByRole("link", { name: "Tasks tagged home" }));
    await waitFor(() => expect(last()?.search.getAll("tag")).toEqual(["urgent", "home"]));
    expect(box.value).toBe("#urgent #home");
    fireEvent.click(screen.getByRole("button", { name: "Clear the search" }));
    // The list without the filter, as it was loaded before (it may come from the cache).
    expect(await screen.findByRole("link", { name: "Untagged" })).toBeTruthy();
  });

  it("clears the search and the status filter from an empty result, keeping the view and the sort", async () => {
    const calls = fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "GET /api/stats": () => ({ body: STATS }),
      "GET /api/tasks": () => ({ body: [], total: 0 }),
    });
    renderApp(<AllTasksPage />, { route: "/?q=nothing&status=done&sort=title", path: "/" });
    expect(await screen.findByText("No matching tasks")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Clear filters" }));
    const last = () => calls.filter((c) => c.path === "/api/tasks").at(-1)?.search;
    await waitFor(() => expect(last()?.get("q")).toBeNull());
    expect([last()?.get("status"), last()?.get("sort")]).toEqual(["all", "title"]);
    expect(screen.getByRole<HTMLInputElement>("combobox", { name: "Search tasks" }).value).toBe("");
  });

  it("applies the filters written in the search box on Enter, and Escape puts back the applied ones", async () => {
    const calls = fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "GET /api/stats": () => ({ body: STATS }),
      "GET /api/tasks": () => ({ body: [], total: 0 }),
    });
    renderApp(<AllTasksPage />);
    const box = await screen.findByRole<HTMLInputElement>("combobox", { name: "Search tasks" });
    fireEvent.change(box, { target: { value: "login #Bug !HIGH is:milestone is:run !urgent" } });
    fireEvent.keyDown(box, { key: "Enter" });
    const last = () => calls.filter((c) => c.path === "/api/tasks").at(-1);
    await waitFor(() => expect(last()?.search.get("tag")).toBe("bug"));
    expect(Object.fromEntries(last()?.search ?? [])).toMatchObject({
      q: "login !urgent",
      priority: "high",
      type: "schedule,milestone",
    });
    // Written back in one order; a word that is not a filter is said to be searched as text.
    expect(box.value).toBe("#bug !high is:run is:milestone login !urgent");
    expect(screen.getByText(/Not a filter \(see \?\), searched as text: !urgent/)).toBeTruthy();

    fireEvent.change(box, { target: { value: "something else" } });
    fireEvent.keyDown(box, { key: "Escape" });
    expect(box.value).toBe("#bug !high is:run is:milestone login !urgent");
  });

  it("offers what completes a filter being typed: the arrows choose, Enter writes it", async () => {
    fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "GET /api/stats": () => ({ body: STATS }),
      "GET /api/tasks": () => ({ body: [], total: 0 }),
      "GET /api/tags": () => ({
        body: [
          { name: "bug", tasks: 4 },
          { name: "build", tasks: 2 },
        ],
      }),
    });
    renderApp(<AllTasksPage />);
    const box = await screen.findByRole<HTMLInputElement>("combobox", { name: "Search tasks" });
    box.focus();
    fireEvent.change(box, { target: { value: "login #bu", selectionStart: 9 } });
    const list = await screen.findByRole("listbox", { name: "Suggestions" });
    expect(
      within(list)
        .getAllByRole("option")
        .map((o) => o.textContent),
    ).toEqual(["#bug4 tasks", "#build2 tasks"]);
    expect(box.getAttribute("aria-expanded")).toBe("true");
    fireEvent.keyDown(box, { key: "ArrowDown" });
    expect(within(list).getByRole("option", { selected: true }).textContent).toContain("#build");
    fireEvent.keyDown(box, { key: "Enter" });
    expect(box.value).toBe("login #build ");

    // In the middle of the text too; the caret is after the word at once, before the next key.
    fireEvent.change(box, { target: { value: "#bu login", selectionStart: 3, selectionEnd: 3 } });
    fireEvent.keyDown(box, { key: "Enter" });
    expect(box.value).toBe("#bug login");
    expect(box.selectionStart).toBe("#bug ".length);
    expect(box.getAttribute("aria-expanded")).toBe("false");

    // The priorities after "!", picked with the mouse; Escape closes the list without changing the text.
    fireEvent.change(box, { target: { value: "!", selectionStart: 1 } });
    fireEvent.keyDown(box, { key: "Escape" });
    expect(box.getAttribute("aria-expanded")).toBe("false");
    expect(box.value).toBe("!");
    fireEvent.change(box, { target: { value: "!l", selectionStart: 2 } });
    fireEvent.click(await screen.findByRole("option", { name: /!low/ }));
    expect(box.value).toBe("!low ");
  });

  it("explains what can be written in the search box", async () => {
    fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "GET /api/stats": () => ({ body: STATS }),
      "GET /api/tasks": () => ({ body: [], total: 0 }),
    });
    renderApp(<AllTasksPage />);
    const help = await screen.findByRole("button", { name: "How to search" });
    expect(help.getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(help);
    expect(help.getAttribute("aria-expanded")).toBe("true");
    expect(await screen.findByText("is:task, is:run, is:milestone")).toBeTruthy();
  });

  it("loads the next tasks on Show more, and refreshes every loaded one after a change", async () => {
    const all = Array.from({ length: 70 }, (_, i) => makeTask({ id: i + 1, title: `Task ${i + 1}` }));
    const calls = fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "GET /api/stats": () => ({ body: STATS }),
      "GET /api/tasks": ({ search }) => {
        const from = Number(search.get("offset") ?? 0);
        // Like the server: the total comes with the first page only.
        return { body: all.slice(from, from + Number(search.get("limit"))), total: from ? undefined : all.length };
      },
      "PATCH /api/tasks/1": () => {
        // Finished tasks go last: every other task moves up by one.
        const [first] = all.splice(0, 1);
        if (first) all.push({ ...first, status: "done", version: 2 });
        return { body: all.at(-1) };
      },
    });
    renderApp(<AllTasksPage />);
    const list = await screen.findByRole("list", { name: "Tasks" });
    const titles = () =>
      within(list)
        .getAllByRole("listitem")
        .map((li) => li.getAttribute("data-id"));
    expect(titles()).toHaveLength(50);
    expect(screen.getByText("Showing 50 of 70")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Show more" }));
    await waitFor(() => expect(titles()).toHaveLength(70));
    expect(screen.queryByRole("button", { name: "Show more" })).toBeNull();
    expect(screen.getByText("70 tasks")).toBeTruthy();
    calls.length = 0;
    fireEvent.click(within(list).getByRole("button", { name: 'Mark "Task 1" as done' }));
    await waitFor(() => expect(titles().at(-1)).toBe("1"));
    expect(titles()).toHaveLength(70);
    // In one request, not page by page.
    const asked = calls
      .filter((c) => c.path === "/api/tasks")
      .map((c) => [c.search.get("offset"), c.search.get("limit")]);
    expect(asked).toEqual([[null, "100"]]);
  });
});

describe("TaskListPage, the runs of a schedule", () => {
  function open() {
    let tasks = [
      makeTask({ id: 1, title: "Weekly report", type: "schedule", schedule: { id: 2, run_no: 3 } }),
      makeTask({ id: 2, title: "Pay rent" }),
    ];
    const calls = fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "GET /api/stats": () => ({ body: STATS }),
      "GET /api/tasks": () => ({ body: tasks, total: tasks.length }),
      "PATCH /api/tasks/1": () => {
        tasks = tasks.filter((t) => t.id !== 1);
        return { body: makeTask({ id: 1, title: "Weekly report", status: "skipped", version: 2 }) };
      },
    });
    renderApp(<AllTasksPage />, { route: "/", path: "/" });
    return calls;
  }

  it("skips a run only once asked, since a skipped run cannot be taken back", async () => {
    const calls = open();
    fireEvent.click(await screen.findByRole("button", { name: 'Skip "Weekly report"' }));
    const dialog = await screen.findByRole("dialog", { name: "Skip this run?" });
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(calls.some((c) => c.method === "PATCH")).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: 'Skip "Weekly report"' }));
    fireEvent.click(screen.getByRole("button", { name: "Skip run" }));
    await waitFor(() =>
      expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ status: "skipped", version: 1 }),
    );
    expect(await screen.findByText("Run skipped")).toBeTruthy();
    await waitFor(() => expect(document.activeElement?.textContent).toBe("Pay rent"));
  });
});

describe("TaskListPage, when an agent changes the tasks", () => {
  /** The tasks left after the agent finished one: the lists on screen are loaded again. */
  async function open() {
    let tasks = [1, 2, 3].map((id) => makeTask({ id, title: `Task ${id}` }));
    fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "GET /api/stats": () => ({ body: STATS }),
      "GET /api/tasks": () => ({ body: tasks, total: tasks.length }),
    });
    const { client } = renderApp(<AllTasksPage />, { route: "/", path: "/" });
    await screen.findByRole("list", { name: "Tasks" });
    return async (id: number) => {
      tasks = tasks.filter((t) => t.id !== id);
      await act(() => client.invalidateQueries());
      await waitFor(() => expect(screen.queryByRole("link", { name: `Task ${id}` })).toBeNull());
    };
  }

  it("moves the focus of a task that left to the one now in its place", async () => {
    const finished = await open();
    screen.getByRole("link", { name: "Task 2" }).focus();
    await finished(1);
    expect(document.activeElement?.textContent).toBe("Task 2");
    await finished(2);
    await waitFor(() => expect(document.activeElement?.textContent).toBe("Task 3"));
  });

  it("leaves the focus where the person put it", async () => {
    const finished = await open();
    screen.getByRole("link", { name: "Task 2" }).focus();
    const search = screen.getByRole("combobox", { name: /search/i });
    search.focus();
    await finished(2);
    expect(document.activeElement).toBe(search);
  });

  it("unselects a task that left, and says so until the selection changes", async () => {
    const finished = await open();
    fireEvent.click(screen.getByRole("button", { name: "Select" }));
    fireEvent.click(screen.getByRole("checkbox", { name: "Select all shown" }));
    expect(await screen.findByText("3 selected")).toBeTruthy();
    await finished(2);
    expect(await screen.findByText("2 selected, 1 left the list")).toBeTruthy();
    fireEvent.click(screen.getByRole("checkbox", { name: 'Select "Task 1"' }));
    expect(await screen.findByText("1 selected")).toBeTruthy();
  });
});

describe("TaskListPage keys", () => {
  // An action looks at the focus a frame after it is done: that of one test must not fall in the next.
  afterEach(() => new Promise<void>((done) => requestAnimationFrame(() => done())));

  function open() {
    let tasks = [
      makeTask({ id: 1, title: "Write the report" }),
      makeTask({ id: 2, title: "Call the bank" }),
      makeTask({ id: 3, title: "Pay rent" }),
    ];
    const calls = fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "GET /api/stats": () => ({ body: STATS }),
      "GET /api/tasks": () => ({ body: tasks, total: tasks.length }),
      "PATCH /api/tasks/2": ({ body }) => {
        tasks = tasks.filter((t) => t.id !== 2);
        return { body: makeTask({ id: 2, title: "Call the bank", ...(body as object), version: 2 }) };
      },
      "DELETE /api/tasks/3": () => ({ body: makeTask({ id: 3, title: "Pay rent" }) }),
    });
    renderApp(<AllTasksPage />, { route: "/", path: "/" });
    return calls;
  }
  const focused = () => document.activeElement?.textContent;
  const press = (key: string, init: object = {}) =>
    fireEvent.keyDown(document.activeElement ?? document.body, { key, ...init });

  it("j and k move between the tasks", async () => {
    open();
    await screen.findByRole("list", { name: "Tasks" });
    press("j");
    expect(focused()).toBe("Write the report");
    press("j");
    press("j");
    press("j");
    expect(focused()).toBe("Pay rent");
    press("k");
    expect(focused()).toBe("Call the bank");
  });

  it("x marks the task done, and the focus stays in the list", async () => {
    const calls = open();
    await screen.findByRole("list", { name: "Tasks" });
    press("j");
    press("j");
    press("x");
    await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ status: "done", version: 1 }));
    expect(await screen.findByText("Marked as done")).toBeTruthy();
    await waitFor(() => expect(focused()).toBe("Pay rent")); // the row now in the place of the one that left
  });

  it("offers to undo marking a task done, back to the status it had", async () => {
    const calls = open();
    await screen.findByRole("list", { name: "Tasks" });
    press("j");
    press("j");
    press("x");
    fireEvent.click(await screen.findByRole("button", { name: "Undo" }));
    await waitFor(() =>
      expect(calls.filter((c) => c.method === "PATCH").map((c) => c.body)).toEqual([
        { status: "done", version: 1 },
        { status: "open", version: 2 },
      ]),
    );
    expect(await screen.findByText("Reopened")).toBeTruthy();
  });

  it("the Done button keeps the focus in the list when its task leaves it", async () => {
    open();
    const box = await screen.findByRole("button", { name: 'Mark "Call the bank" as done' });
    box.focus();
    fireEvent.click(box);
    expect(await screen.findByText("Marked as done")).toBeTruthy();
    await waitFor(() => expect(focused()).toBe("Pay rent"));
  });

  it("e edits the task, and Delete asks before moving it to the trash", async () => {
    const calls = open();
    await screen.findByRole("list", { name: "Tasks" });
    press("k");
    press("j");
    press("j");
    press("j");
    press("Delete");
    expect(screen.getByRole("heading", { name: "Move to trash?" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Move to trash" }));
    await waitFor(() => expect(calls.some((c) => c.method === "DELETE" && c.path === "/api/tasks/3")).toBe(true));

    press("k");
    press("e");
    expect(screen.getByTestId("landed").textContent).toBe("/tasks/2/edit");
  });

  it("are off while typing and with Ctrl, Cmd or Alt", async () => {
    const calls = open();
    await screen.findByRole("list", { name: "Tasks" });
    press("j", { ctrlKey: true });
    expect(focused()).not.toBe("Write the report");
    const search = screen.getByRole("combobox", { name: "Search tasks" });
    search.focus();
    fireEvent.keyDown(search, { key: "j" });
    expect(document.activeElement).toBe(search);
    expect(calls.some((c) => c.method !== "GET")).toBe(false);
  });
});
