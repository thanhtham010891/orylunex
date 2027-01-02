import { CONFLICT_TEXT } from "../../shared/api/errors";
import { createEvent, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Link } from "react-router";
import { describe, expect, it } from "vitest";
import { makeTask } from "../../features/tasks/testing";
import { fakeApi, renderApp } from "../../shared/test/render";
import { TaskDetailPage } from "./TaskDetailPage";

const quiet = {
  "GET /api/projects": () => ({ body: [] }),
  "GET /api/tasks/3/history": () => ({ body: [], total: 0 }),
  "GET /api/tasks/3/dependencies": () => ({ body: { blocked_by: [], blocking: [] } }),
  "GET /api/tasks/3/mentions": () => ({ body: { mentions: [], mentioned_in: [] } }),
  "GET /api/tasks/3/attachments": () => ({ body: [] }),
};

/** The tabs of the page, not those of a markdown field (Write, Preview). */
const pageTabs = () => within(screen.getByRole("tablist", { name: "Task details" }));

describe("TaskDetailPage", () => {
  it("asks for its comments, files and questions along with the task, not after it", () => {
    const calls = fakeApi({ ...quiet, "GET /api/tasks/3": () => ({ body: makeTask({ id: 3 }) }) });
    renderApp(<TaskDetailPage />, { route: "/tasks/3", path: "/tasks/:taskId" });
    // Nothing was answered yet.
    expect(calls.map((c) => c.path).sort()).toEqual([
      "/api/attachment-limits",
      "/api/projects",
      "/api/proposals",
      "/api/questions",
      "/api/tasks/3",
      "/api/tasks/3/attachments",
      "/api/tasks/3/history",
      "/api/tasks/3/mentions",
    ]);
  });

  it("offers the agents of the project's team only, as nobody runs another one there", async () => {
    fakeApi({
      ...quiet,
      "GET /api/tasks/3": () => ({
        body: makeTask({
          id: 3,
          project_id: 1,
          project: { id: 1, name: "Web", color: "red" },
          assignee: { id: 3, name: "web-1", kind: "agent" },
        }),
      }),
      "GET /api/actors": () => [
        { id: 1, name: "alice", kind: "human", disabled: false },
        ...["lead-bot", "web-1", "off-1", "dismissed-1", "web-2"].map((name, i) => ({
          id: i + 2,
          name,
          kind: "agent",
        })),
      ],
      "GET /api/projects/1/team": () => ({
        lead: { id: 2, name: "lead-bot", disabled: false },
        teammates: [
          { id: 3, name: "web-1", disabled: false },
          { id: 4, name: "off-1", disabled: true },
          { id: 6, name: "web-2", disabled: false },
        ],
      }),
    });
    renderApp(<TaskDetailPage />, { route: "/tasks/3", path: "/tasks/:taskId" });
    const select = await screen.findByLabelText("Assignee");
    await waitFor(() =>
      expect(
        within(select)
          .getAllByRole("option")
          .map((o) => o.textContent),
      ).toEqual(["Nobody", "alice", "lead-bot", "web-1", "web-2"]),
    );
    // In a comment: those a call reaches, the PM and the teammate at work on the task.
    fireEvent.change(screen.getByLabelText("Comment"), { target: { value: "@", selectionStart: 1 } });
    const called = screen.getByRole("listbox", { name: "Agents to call" });
    expect(
      within(called)
        .getAllByRole("option")
        .map((o) => o.textContent),
    ).toEqual(["@2lead-bot", "@3web-1"]);
  });

  it("shows the description as markdown", async () => {
    fakeApi({
      ...quiet,
      "GET /api/tasks/3": () => ({
        body: makeTask({ id: 3, title: "Write the report", description: "Read **the brief** at https://example.com" }),
      }),
    });
    renderApp(<TaskDetailPage />, { route: "/tasks/3", path: "/tasks/:taskId" });
    expect((await screen.findByText("the brief")).tagName).toBe("STRONG");
    expect(screen.getByRole("link", { name: "https://example.com" })).toBeTruthy();
  });

  it("shows each property once, in Properties with the form's Edit; under the title only what warns", async () => {
    fakeApi({
      ...quiet,
      "GET /api/tasks/3": () => ({ body: makeTask({ id: 3, title: "Write the report", due: "2099-03-04" }) }),
    });
    renderApp(<TaskDetailPage />, { route: "/tasks/3", path: "/tasks/:taskId" });
    const properties = await screen.findByRole("complementary", { name: /Properties/ });
    expect(screen.getAllByText("Mar 4, 2099")).toHaveLength(1);
    expect(screen.getAllByRole("link", { name: /^Edit/ }).map((link) => link.getAttribute("href"))).toEqual([
      "/tasks/3/edit",
    ]);
    expect(within(properties).getByRole("link", { name: /^Edit/ })).toBeTruthy();
  });

  it("warns under the title of a task that is late", async () => {
    fakeApi({
      ...quiet,
      "GET /api/tasks/3": () => ({ body: makeTask({ id: 3, title: "Pay", due: "2020-01-02", overdue: true }) }),
    });
    renderApp(<TaskDetailPage />, { route: "/tasks/3", path: "/tasks/:taskId" });
    // Under the title as well as in Properties: a warning is worth saying twice.
    await waitFor(() => expect(screen.getAllByText(/^Overdue · /)).toHaveLength(2));
  });

  it("shows the task and changes its status", async () => {
    const calls = fakeApi({
      ...quiet,
      "GET /api/tasks/3": () => ({ body: makeTask({ id: 3, title: "Write the report", version: 2 }) }),
      "PATCH /api/tasks/3": ({ body }) => ({
        body: makeTask({ id: 3, title: "Write the report", ...(body as object), version: 3 }),
      }),
    });
    renderApp(<TaskDetailPage />, { route: "/tasks/3", path: "/tasks/:taskId" });
    expect(await screen.findByRole("heading", { name: "Write the report" })).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Status"), { target: { value: "c:in_progress" } });
    await waitFor(() =>
      expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ status: "in_progress", version: 2 }),
    );
  });

  it("marks the task done from its header, then offers to reopen it", async () => {
    let task = makeTask({ id: 3, title: "Write the report", version: 2 });
    const calls = fakeApi({
      ...quiet,
      "GET /api/tasks/3": () => ({ body: task }),
      "PATCH /api/tasks/3": ({ body }) => {
        task = makeTask({ ...task, ...(body as object), version: task.version + 1 });
        return { body: task };
      },
    });
    renderApp(<TaskDetailPage />, { route: "/tasks/3", path: "/tasks/:taskId" });
    fireEvent.click(await screen.findByRole("button", { name: "Mark as done" }));
    await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ status: "done", version: 2 }));
    fireEvent.click(await screen.findByRole("button", { name: "Reopen" }));
    await waitFor(() =>
      expect(calls.filter((c) => c.method === "PATCH").at(-1)?.body).toEqual({ status: "open", version: 3 }),
    );
  });

  it("offers to move the tasks that follow when the due date moved, and moves them on request", async () => {
    const task = makeTask({ id: 3, title: "Design", due: "2026-12-15", version: 2 });
    const plan = (n: number) => ({
      days: 2,
      tasks: Array.from({ length: n }, (_, i) => ({
        id: 10 + i,
        title: `Build ${i}`,
        project_id: null,
        start_date: null,
        due: { from: "2026-12-17", to: "2026-12-21" },
        version: 4,
      })),
      last_due: n ? { from: "2026-12-17", to: "2026-12-21" } : null,
      plan: `plan-${n}`,
    });
    const calls = fakeApi({
      ...quiet,
      "GET /api/tasks/3": () => ({ body: task }),
      "PATCH /api/tasks/3": () => ({ body: { ...task, due: "2026-12-17", version: 3 } }),
      "POST /api/tasks/3/followers/shift": () => plan(9),
    });
    renderApp(<TaskDetailPage />, { route: "/tasks/3", path: "/tasks/:taskId" });
    fireEvent.click(await screen.findByRole("button", { name: /^Change due date/ }));
    fireEvent.change(screen.getByLabelText("Due date"), { target: { value: "2026-12-17" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));

    const dialog = await screen.findByRole("dialog");
    expect(dialog.textContent).toContain('"Design" is now due 2 working days later. 9 tasks wait for it');
    expect(dialog.textContent).toContain("and 1 more");
    const shifts = () => calls.filter((c) => c.path === "/api/tasks/3/followers/shift").map((c) => c.body);
    expect(shifts()).toEqual([{ old_date: "2026-12-15", new_date: "2026-12-17", dry_run: true }]);
    fireEvent.click(screen.getByRole("button", { name: "Move 9 tasks" }));
    expect(await screen.findByText("Moved 9 tasks by 2 working days")).toBeTruthy();
    // The tasks the dialog showed, at the versions and dates it showed: if anything changed meanwhile, none moves.
    expect(shifts().at(-1)).toEqual({
      old_date: "2026-12-15",
      new_date: "2026-12-17",
      dry_run: false,
      tasks: Array.from({ length: 9 }, (_, i) => ({ id: 10 + i, version: 4 })),
      plan: "plan-9",
    });
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    // The next change of the due date offers the move again.
    fireEvent.click(await screen.findByRole("button", { name: /^Change due date/ }));
    fireEvent.change(screen.getByLabelText("Due date"), { target: { value: "2026-12-18" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByRole("dialog")).toBeTruthy();
  });

  it("says so when a task that follows changed before the move, and asks again with the new plan", async () => {
    const task = makeTask({ id: 3, title: "Design", due: "2026-12-15", version: 2 });
    const follower = { id: 10, title: "Build", project_id: null, start_date: null, version: 1 };
    let previews = 0;
    const calls = fakeApi({
      ...quiet,
      "GET /api/tasks/3": () => ({ body: task }),
      "PATCH /api/tasks/3": () => ({ body: { ...task, due: "2026-12-17", version: 3 } }),
      "POST /api/tasks/3/followers/shift": ({ body }) =>
        (body as { dry_run: boolean }).dry_run
          ? {
              body: {
                days: 2,
                // Someone renamed the follower meanwhile: the second preview shows it.
                tasks: [
                  {
                    ...follower,
                    title: previews++ ? "Build v2" : "Build",
                    due: { from: "2026-12-17", to: "2026-12-21" },
                  },
                ],
                last_due: null,
                plan: `p${previews}`,
              },
            }
          : {
              status: 409,
              body: { detail: "Task 10 changed since the preview: nothing moved", code: "followers_changed" },
            },
    });
    renderApp(<TaskDetailPage />, { route: "/tasks/3", path: "/tasks/:taskId" });
    fireEvent.click(await screen.findByRole("button", { name: /^Change due date/ }));
    fireEvent.change(screen.getByLabelText("Due date"), { target: { value: "2026-12-17" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    fireEvent.click(await screen.findByRole("button", { name: "Move 1 task" }));
    expect(
      await screen.findByText(
        /^The tasks that follow, or the working days, changed in the meantime, so none was moved/,
      ),
    ).toBeTruthy();
    // The dialog comes back with a new preview, never with the old one.
    const again = await screen.findByRole("dialog");
    expect(await within(again).findByText("Build v2")).toBeTruthy();
    expect(within(again).queryByText("Build")).toBeNull();
    expect(calls.filter((c) => c.path === "/api/tasks/3/followers/shift")).toHaveLength(3);
  });

  it("says nothing when no task follows", async () => {
    const task = makeTask({ id: 3, title: "Alone", due: "2026-12-15" });
    const calls = fakeApi({
      ...quiet,
      "GET /api/tasks/3": () => ({ body: task }),
      "PATCH /api/tasks/3": () => ({ body: { ...task, due: "2026-12-17", version: 2 } }),
      "POST /api/tasks/3/followers/shift": () => ({ body: { days: 2, tasks: [], last_due: null, plan: "p" } }),
    });
    renderApp(<TaskDetailPage />, { route: "/tasks/3", path: "/tasks/:taskId" });
    fireEvent.click(await screen.findByRole("button", { name: /^Change due date/ }));
    fireEvent.change(screen.getByLabelText("Due date"), { target: { value: "2026-12-17" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.some((c) => c.path === "/api/tasks/3/followers/shift")).toBe(true));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("never carries a move of one task's due date to the next task opened", async () => {
    const first = makeTask({ id: 3, title: "Alone", due: "2026-12-15" });
    const second = makeTask({ id: 4, title: "Design", due: "2026-12-20" });
    const calls = fakeApi({
      ...quiet,
      "GET /api/tasks/3": () => ({ body: first }),
      "PATCH /api/tasks/3": () => ({ body: { ...first, due: "2026-12-17", version: 2 } }),
      "POST /api/tasks/3/followers/shift": () => ({ body: { days: 2, tasks: [], last_due: null, plan: "p" } }),
      "GET /api/tasks/4": () => ({ body: second }),
      "GET /api/tasks/4/history": () => ({ body: [], total: 0 }),
      "GET /api/tasks/4/dependencies": () => ({ body: { blocked_by: [], blocking: [] } }),
      "GET /api/tasks/4/mentions": () => ({ body: { mentions: [], mentioned_in: [] } }),
      "GET /api/tasks/4/attachments": () => ({ body: [] }),
      "POST /api/tasks/4/followers/shift": () => ({
        body: {
          days: 2,
          tasks: [{ id: 10, title: "Build", project_id: null, start_date: null, due: null, version: 1 }],
          last_due: null,
          plan: "p4",
        },
      }),
    });
    renderApp(
      <>
        <Link to="/tasks/4">Next task</Link>
        <TaskDetailPage />
      </>,
      { route: "/tasks/3", path: "/tasks/:taskId" },
    );
    fireEvent.click(await screen.findByRole("button", { name: /^Change due date/ }));
    fireEvent.change(screen.getByLabelText("Due date"), { target: { value: "2026-12-17" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    await waitFor(() => expect(calls.some((c) => c.path === "/api/tasks/3/followers/shift")).toBe(true));

    fireEvent.click(screen.getByRole("link", { name: "Next task" }));
    expect(await screen.findByRole("heading", { name: "Design" })).toBeTruthy();
    await waitFor(() => expect(calls.some((c) => c.path === "/api/tasks/4/attachments")).toBe(true));
    expect(calls.some((c) => c.path === "/api/tasks/4/followers/shift")).toBe(false);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("moves the task to the trash and goes back to the list", async () => {
    const calls = fakeApi({
      ...quiet,
      "GET /api/tasks/3": () => ({ body: makeTask({ id: 3, title: "Write the report" }) }),
      "DELETE /api/tasks/3": () => ({
        body: makeTask({ id: 3, title: "Write the report", deleted_at: "2026-12-12T00:00:00+00:00" }),
      }),
    });
    renderApp(<TaskDetailPage />, { route: "/tasks/3", path: "/tasks/:taskId" });
    fireEvent.click(await screen.findByRole("button", { name: "Delete" }));
    // It asks first: cancelled, nothing moves.
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel" }));
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(screen.getByRole("heading", { name: "Move to trash?" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Move to trash" }));
    expect((await screen.findByTestId("landed")).textContent).toBe("/");
    expect(calls.some((c) => c.method === "DELETE")).toBe(true);
  });

  it("ticks a step of the description and saves it with the task's version", async () => {
    const task = makeTask({ id: 3, title: "Write the report", description: "Steps:\n\n- [x] Outline\n- [ ] Draft" });
    const calls = fakeApi({
      ...quiet,
      "GET /api/tasks/3": () => ({ body: task }),
      "PATCH /api/tasks/3": ({ body }) => ({ body: { ...task, ...(body as object), version: 2 } }),
    });
    renderApp(<TaskDetailPage />, { route: "/tasks/3", path: "/tasks/:taskId" });
    fireEvent.click(await screen.findByRole("checkbox", { name: "Draft" }));
    await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
    expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({
      description: "Steps:\n\n- [x] Outline\n- [x] Draft",
      version: 1,
    });
  });

  it("says so when a tick comes after someone else's change", async () => {
    const task = makeTask({ id: 3, description: "- [ ] Draft" });
    fakeApi({
      ...quiet,
      "GET /api/tasks/3": () => ({ body: task }),
      "PATCH /api/tasks/3": () => ({
        status: 409,
        body: { detail: "changed", code: "version_conflict", current: { ...task, version: 2 } },
      }),
    });
    renderApp(<TaskDetailPage />, { route: "/tasks/3", path: "/tasks/:taskId" });
    fireEvent.click(await screen.findByRole("checkbox", { name: "Draft" }));
    expect(await screen.findByText(CONFLICT_TEXT)).toBeTruthy();
  });

  it("asks before removing a blocker", async () => {
    const blocker = {
      id: 8,
      title: "Collect the numbers",
      status: "open" as const,
      project_id: null,
      start_date: null,
      start_time: null,
      due: null,
      due_time: null,
    };
    const calls = fakeApi({
      ...quiet,
      "GET /api/tasks/3": () => ({ body: makeTask({ id: 3, title: "Write the report" }) }),
      "GET /api/tasks/3/dependencies": () => ({ body: { blocked_by: [blocker], blocking: [] } }),
      "DELETE /api/tasks/3/dependencies/8": () => ({ status: 204 }),
    });
    renderApp(<TaskDetailPage />, { route: "/tasks/3", path: "/tasks/:taskId" });
    // Links is a tab next to the description; its count shows before it is opened.
    const tab = await screen.findByRole("tab", { name: /^Links/ });
    await waitFor(() => expect(tab.textContent).toBe("Links1"));
    fireEvent.click(tab);
    fireEvent.click(await screen.findByRole("button", { name: 'Remove blocker "Collect the numbers"' }));
    expect(screen.getByRole("heading", { name: "Remove blocker?" })).toBeTruthy();
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel" }));
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: 'Remove blocker "Collect the numbers"' }));
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Remove" }));
    expect(await screen.findByText('Removed blocker "Collect the numbers"')).toBeTruthy();
  });

  it("links the tasks its description mentions, and lists those that mention it", async () => {
    const mentioned = { title: "Pay the bill", type: "normal", project_id: null } as const;
    fakeApi({
      ...quiet,
      "GET /api/tasks/3": () => ({
        body: makeTask({ id: 3, title: "Write the report", description: "After #7 and #8, not #9" }),
      }),
      "GET /api/tasks/3/mentions": () => ({
        body: {
          mentions: [
            { id: 7, status: "done", in_trash: false, ...mentioned },
            { id: 8, status: "open", in_trash: true, ...mentioned, title: "Old idea" },
          ],
          mentioned_in: [{ id: 11, status: "open", in_trash: false, ...mentioned, title: "Close the month" }],
        },
      }),
    });
    renderApp(<TaskDetailPage />, { route: "/tasks/3", path: "/tasks/:taskId" });
    const link = await screen.findByRole("link", { name: "#7 Pay the bill" });
    expect(link.getAttribute("href")).toBe("/tasks/7");
    expect(screen.getByText("Old idea").closest("a")).toBeNull();
    expect(screen.getByText("#9").closest("a")).toBeNull(); // no such task: plain text

    const tab = screen.getByRole("tab", { name: /^Links/ });
    await waitFor(() => expect(tab.textContent).toBe("Links3"));
    fireEvent.click(tab);
    const into = screen.getByRole("list", { name: "Mentioned in" });
    expect(within(into).getByRole("link", { name: "Close the month" }).getAttribute("href")).toBe("/tasks/11");
    expect(within(screen.getByRole("list", { name: "Mentions" })).getByText("Old idea (in trash)")).toBeTruthy();
  });

  it("lists the four kinds of links in order, and leaves out the empty ones", async () => {
    const linked = (id: number, title: string) => ({
      id,
      title,
      status: "open" as const,
      project_id: null,
      start_date: null,
      start_time: null,
      due: null,
      due_time: null,
    });
    const mention = (id: number, title: string) => ({
      id,
      title,
      status: "open",
      type: "normal",
      project_id: null,
      in_trash: false,
    });
    fakeApi({
      ...quiet,
      "GET /api/tasks/3": () => ({ body: makeTask({ id: 3, title: "Write the report" }) }),
      "GET /api/tasks/3/dependencies": () => ({
        body: { blocked_by: [linked(8, "Collect")], blocking: [linked(9, "Send")] },
      }),
      "GET /api/tasks/3/mentions": () => ({
        body: { mentions: [mention(7, "Pay")], mentioned_in: [mention(11, "Close")] },
      }),
    });
    renderApp(<TaskDetailPage />, { route: "/tasks/3#links", path: "/tasks/:taskId" });
    await waitFor(() =>
      expect(screen.getAllByRole("heading", { level: 3 }).map((h) => h.textContent)).toEqual([
        "Blocked by",
        "Blocking",
        "Mentioned in",
        "Mentions",
      ]),
    );
    expect(screen.getByRole("tab", { name: /^Links/ }).textContent).toBe("Links4");
  });

  it("adds + to the count when a group holds only the newest, and says so when links cannot load", async () => {
    const blocked = (id: number) => ({
      id,
      title: `Waiting ${id}`,
      status: "open" as const,
      project_id: null,
      start_date: null,
      start_time: null,
      due: null,
      due_time: null,
    });
    fakeApi({
      ...quiet,
      "GET /api/tasks/3": () => ({ body: makeTask({ id: 3, title: "Write the report" }) }),
      "GET /api/tasks/3/dependencies": () => ({
        body: { blocked_by: [], blocking: Array.from({ length: 50 }, (_, i) => blocked(i + 10)) },
      }),
    });
    renderApp(<TaskDetailPage />, { route: "/tasks/3#links", path: "/tasks/:taskId" });
    const tab = await screen.findByRole("tab", { name: /^Links/ });
    await waitFor(() => expect(tab.textContent).toBe("Links50+"));
    expect(screen.getByText("The newest 50; older ones are not listed.")).toBeTruthy();
  });

  it("says so when the links cannot be loaded", async () => {
    fakeApi({
      ...quiet,
      "GET /api/tasks/3": () => ({ body: makeTask({ id: 3, title: "Write the report" }) }),
      "GET /api/tasks/3/mentions": () => ({ status: 500, body: { detail: "Boom" } }),
    });
    renderApp(<TaskDetailPage />, { route: "/tasks/3#links", path: "/tasks/:taskId" });
    expect(await screen.findByText("The links could not be loaded. Reload the page to try again.")).toBeTruthy();
  });

  it("shows a run's mentions only, and says how to link when there is nothing", async () => {
    const calls = fakeApi({
      ...quiet,
      "GET /api/tasks/3": () => ({
        body: makeTask({ id: 3, title: "Weekly report", type: "schedule", schedule: { id: 2, run_no: 4 } }),
      }),
    });
    renderApp(<TaskDetailPage />, { route: "/tasks/3#links", path: "/tasks/:taskId" });
    expect(await screen.findByText(/No links yet\. Write #3 in another task's description/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Add blocker" })).toBeNull();
    expect(calls.some((c) => c.path.endsWith("/dependencies"))).toBe(false);
  });

  it("shows its tabs in order, opens the one the URL's hash names, and its history under them", async () => {
    fakeApi({ ...quiet, "GET /api/tasks/3": () => ({ body: makeTask({ id: 3, title: "Write the report" }) }) });
    renderApp(<TaskDetailPage />, { route: "/tasks/3#attachments", path: "/tasks/:taskId" });
    await screen.findByRole("tablist", { name: "Task details" });
    const selected = pageTabs().getByRole("tab", { selected: true });
    expect(selected.textContent).toMatch(/^Attachments/);
    expect(
      pageTabs()
        .getAllByRole("tab")
        .map((t) => t.textContent?.replace(/\d+$/, "")),
    ).toEqual(["Description", "Links", "Attachments"]);
    expect(screen.getByRole("heading", { name: "History" }).closest("[role=tabpanel]")).toBeNull();
  });

  it("opens the Attachments tab when a file is dragged over the page, and ignores one dropped elsewhere", async () => {
    fakeApi({ ...quiet, "GET /api/tasks/3": () => ({ body: makeTask({ id: 3, title: "Write the report" }) }) });
    renderApp(<TaskDetailPage />, { route: "/tasks/3", path: "/tasks/:taskId" });
    const title = await screen.findByRole("heading", { name: "Write the report" });
    expect(screen.queryByRole("button", { name: "Upload" })).toBeNull(); // the tab's actions show with the tab
    fireEvent.dragOver(title, { dataTransfer: { types: ["text/plain"] } });
    expect(pageTabs().getByRole("tab", { selected: true }).textContent).toMatch(/^Description/);
    fireEvent.dragOver(title, { dataTransfer: { types: ["Files"] } });
    expect(pageTabs().getByRole("tab", { selected: true }).textContent).toMatch(/^Attachments/);
    expect(screen.getByRole("button", { name: "Upload" })).toBeTruthy();
    const dropped = createEvent.drop(title, { dataTransfer: { types: ["Files"], files: [] } });
    fireEvent(title, dropped);
    expect(dropped.defaultPrevented).toBe(true);
  });

  it("goes on to the wiki when its number is that of a page, and says when that page is gone", async () => {
    const page = { id: 3, title: "Prices", project_id: 9, in_trash: false };
    const api = (pages: object[]) =>
      fakeApi({
        "GET /api/tasks/3": () => ({ status: 404, body: { detail: "Task 3 not found", code: "is_page" } }),
        "GET /api/mentions/pages": () => pages,
      });
    const show = () => renderApp(<TaskDetailPage />, { route: "/tasks/3", path: "/tasks/:taskId" });
    api([page]);
    const { unmount } = show();
    expect((await screen.findByTestId("landed")).textContent).toBe("/projects/9/wiki/3");
    unmount();
    api([{ ...page, in_trash: true }]);
    show();
    expect(await screen.findByText("Page not found")).toBeTruthy();
  });

  it("lists the pages that mention a task, and those it mentions", async () => {
    const page = (id: number, title: string, in_trash = false) => ({ id, title, project_id: 9, in_trash });
    fakeApi({
      ...quiet,
      "GET /api/tasks/3": () => ({ body: makeTask({ id: 3 }) }),
      "GET /api/tasks/3/mentions": () => ({
        mentions: [],
        mentioned_in: [],
        pages: [page(7, "Words")],
        pages_mentioned_in: [page(8, "Prices"), page(9, "Old", true)],
      }),
    });
    renderApp(<TaskDetailPage />, { route: "/tasks/3#links", path: "/tasks/:taskId" });
    const inside = within(await screen.findByRole("list", { name: "Mentioned in" }));
    expect(inside.getByRole("link", { name: "Prices" }).getAttribute("href")).toBe("/projects/9/wiki/8");
    expect(inside.getByText("Old (in trash)")).toBeTruthy();
    expect(within(screen.getByRole("list", { name: "Mentions" })).getByRole("link", { name: "Words" })).toBeTruthy();
    expect(pageTabs().getByRole("tab", { name: /Links/ }).textContent).toBe("Links3");
  });
});
