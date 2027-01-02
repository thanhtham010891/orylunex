import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Link, Route, Routes, useLocation } from "react-router";
import { describe, expect, it } from "vitest";
import type { Project } from "../../features/projects";
import { makeProject } from "../../features/projects/testing";
import { fakeApi, renderApp } from "../../shared/test/render";
import { ProjectOverviewPage } from "./ProjectOverviewPage";

const stats = { total: 4, open: 2, in_progress: 1, pending: 0, done: 1, overdue: 1, percent_done: 25 };

const change = (id: number, from: number, to: number, actor: string | null, text_kept = false) => ({
  id,
  project_id: 3,
  type: "brief_changed",
  changes: { description: { from, to } },
  created_at: "2026-12-20T09:00:00Z",
  via: null,
  actor: actor ? { id: 1, name: actor, kind: "human" } : null,
  text_kept,
});

const pause = (id: number, type: `agents_${string}` | `orbit_${string}`, actor: string, changes = {}) => ({
  ...change(id, 0, 0, actor),
  type,
  changes,
});

function open(
  description: string,
  route = "/projects/3",
  changes: (ReturnType<typeof change> | ReturnType<typeof pause>)[] = [],
) {
  const calls = fakeApi({
    "GET /api/projects/3": () => makeProject({ id: 3, name: "Website", description }),
    "GET /api/stats": () => stats,
    "GET /api/projects/3/reports": () => ({ total: 0, body: [] }),
    "GET /api/projects/3/history": () => ({ total: changes.length, body: changes }),
  });
  renderApp(
    <Routes>
      <Route path="/projects/:projectId" element={<ProjectOverviewPage />} />
      <Route path="/projects/:projectId/tasks" element={<Landed />} />
    </Routes>,
    { route, path: "*" },
  );
  return calls;
}

function Landed() {
  const { pathname, search } = useLocation();
  return <p data-testid="landed">{pathname + search}</p>;
}

describe("ProjectOverviewPage", () => {
  it("says who wrote and changed the description, in a tab beside it", async () => {
    open("Sell **more**", "/projects/3", [change(2, 7, 12, "Lan"), change(1, 0, 7, "Minh")]);
    const tab = await screen.findByRole("tab", { name: /^History/ });
    await waitFor(() => expect(tab.textContent).toBe("History2"));
    expect(screen.getByRole("tab", { name: "Description" }).getAttribute("aria-selected")).toBe("true");
    fireEvent.click(tab);
    const history = screen.getByRole("tabpanel", { name: /^History/ });
    expect(within(history).getByText("Changed the description")).toBeTruthy();
    expect(within(history).getByText("Wrote the description")).toBeTruthy();
    expect(within(history).getByText(/Lan/)).toBeTruthy();
    expect(within(history).getByText(/Minh/)).toBeTruthy();
    // Editing belongs to the other tab.
    expect(screen.queryByRole("button", { name: "Edit description" })).toBeNull();
  });

  it("names the person who agreed to a description an agent proposed", async () => {
    const by = change(1, 7, 12, "pm-bot");
    const agreed = { ...by, changes: { ...by.changes, agreed_by: { id: 1, name: "Lan", kind: "human" } } };
    open("Sell", "/projects/3", [agreed]);
    fireEvent.click(await screen.findByRole("tab", { name: /^History/ }));
    expect(await screen.findByText("Changed the description, agreed to by Lan")).toBeTruthy();
    expect(screen.getByText(/pm-bot/)).toBeTruthy();
  });

  it("says who paused the agents and who let them work again, among the changes of the description", async () => {
    open("Sell", "/projects/3", [
      pause(9, "orbit_stopped", "Lan", { reason: "login" }),
      pause(8, "orbit_force_stopped", "Lan"),
      pause(7, "orbit_stopped", "Lan"),
      pause(6, "orbit_started", "Lan"),
      pause(5, "orbit_configured", "Lan"),
      pause(4, "agents_resumed", "Lan"),
      change(3, 7, 4, "Minh"),
      pause(2, "agents_paused", "Mai"),
      change(1, 0, 7, "Minh"),
    ]);
    fireEvent.click(await screen.findByRole("tab", { name: /^History/ }));
    await screen.findByText("Paused the agents");
    const entries = within(screen.getByRole("tabpanel", { name: /^History/ })).getAllByRole("listitem");
    const read = [
      /^Orbit stopped by itself/,
      /^Stopped orbit by force.* by Lan$/,
      /^Stopped orbit.* by Lan$/,
      /^Started orbit.* by Lan$/,
      /^Changed the configuration of orbit.* by Lan$/,
      /^Let the agents work again.* by Lan$/,
      /^Changed the description.* by MinhThe text before was not kept$/,
      /^Paused the agents.* by Mai$/,
      /^Wrote the description.* by Minh$/,
    ];
    expect(entries).toHaveLength(read.length);
    for (const [i, line] of read.entries()) expect(entries[i]?.textContent).toMatch(line);
  });

  it("says so when nobody changed the description", async () => {
    open("");
    fireEvent.click(await screen.findByRole("tab", { name: "History" }));
    expect(await screen.findByText("No changes yet.")).toBeTruthy();
  });

  it("keeps the text being typed while the history is looked at", async () => {
    open("Old");
    fireEvent.click(await screen.findByRole("button", { name: "Edit description" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Description" }), { target: { value: "Mine" } });
    fireEvent.click(screen.getByRole("tab", { name: "History" }));
    fireEvent.click(screen.getByRole("tab", { name: "Description" }));
    expect(screen.getByRole<HTMLTextAreaElement>("textbox", { name: "Description" }).value).toBe("Mine");
  });

  it("adds rules by tag at the end of the text being written, once, and saves nothing by itself", async () => {
    const calls = open("Sell tea.");
    fireEvent.click(await screen.findByRole("button", { name: "Edit description" }));
    fireEvent.click(screen.getByRole("button", { name: "Add rules by tag" }));
    const field = screen.getByRole<HTMLTextAreaElement>("textbox", { name: "Description" });
    expect(field.value).toMatch(/^Sell tea\.\n\n## Rules by tag\n\n- `research`: /);
    expect(document.activeElement).toBe(field);
    expect(screen.queryByRole("button", { name: "Add rules by tag" })).toBeNull();
    expect(calls.filter((call) => call.method !== "GET")).toEqual([]);
  });

  it("goes from the preview to the rules it added", async () => {
    open("Sell tea.");
    fireEvent.click(await screen.findByRole("button", { name: "Edit description" }));
    fireEvent.click(screen.getByRole("tab", { name: "Preview" }));
    fireEvent.click(screen.getByRole("button", { name: "Add rules by tag" }));
    expect(document.activeElement).toBe(screen.getByRole("textbox", { name: "Description" }));
  });

  /** A project whose description was changed twice; the first of these changes by 0.2.1, which kept no text. */
  function changed(after: string | null | (() => unknown)) {
    const calls = fakeApi({
      "GET /api/projects/3": () => makeProject({ id: 3, name: "Website", description: "Sell\nto all", version: 4 }),
      "GET /api/stats": () => stats,
      "GET /api/projects/3/reports": () => ({ total: 0, body: [] }),
      "GET /api/projects/3/history": () => ({
        total: 3,
        body: [change(3, 13, 11, "Lan", true), change(2, 7, 13, "Minh"), change(1, 0, 7, "Minh")],
      }),
      "GET /api/projects/3/history/3": () =>
        typeof after === "function" ? after() : { before: "Sell\nto a few", after },
      "PATCH /api/projects/3": ({ body }) => ({ body: makeProject({ id: 3, ...(body as object), version: 5 }) }),
    });
    renderApp(
      <Routes>
        <Route path="/projects/:projectId" element={<ProjectOverviewPage />} />
      </Routes>,
      { route: "/projects/3#history", path: "*" },
    );
    return calls;
  }

  it("opens the text a change replaced, only when asked, and says which were not kept", async () => {
    const calls = changed("Sell\nto all");
    const show = await screen.findByRole("button", { name: "Show what changed" });
    const entries = within(screen.getByRole("tabpanel", { name: /^History/ })).getAllByRole("listitem");
    expect(entries.map((e) => /was not kept/.test(e.textContent ?? ""))).toEqual([false, true, false]);
    expect(calls.some((c) => c.path.endsWith("/history/3"))).toBe(false);
    fireEvent.click(show);
    const removed = await screen.findByText("to a few", { selector: "del span" });
    expect(removed).toBeTruthy();
    expect(screen.getByText("to all", { selector: "ins span" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Hide what changed" }));
    expect(screen.queryByText("What changed")).toBeNull();
  });

  it("puts an old text into the editor, and saves it only when the person does", async () => {
    const calls = changed("Sell\nto all");
    fireEvent.click(await screen.findByRole("button", { name: "Show what changed" }));
    fireEvent.click(await screen.findByRole("button", { name: "Restore the old text" }));
    const field = await screen.findByRole<HTMLTextAreaElement>("textbox", { name: "Description" });
    expect(field.value).toBe("Sell\nto a few");
    expect(document.activeElement).toBe(field);
    const note = document.getElementById(field.getAttribute("aria-describedby") ?? "");
    expect(note?.textContent).toMatch(/^This is the old text/);
    expect(calls.some((c) => c.method === "PATCH")).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Description saved")).toBeTruthy();
    expect(saved(calls)).toEqual([{ description: "Sell\nto a few", version: 4 }]);
  });

  it("takes the focus into the editor once, and not each time its tab is shown", async () => {
    changed("Sell\nto all");
    fireEvent.click(await screen.findByRole("button", { name: "Show what changed" }));
    fireEvent.click(await screen.findByRole("button", { name: "Restore the old text" }));
    const tab = await screen.findByRole("tab", { name: "Description", selected: true });
    tab.focus();
    fireEvent.keyDown(tab, { key: "ArrowRight" });
    fireEvent.keyDown(await screen.findByRole("tab", { name: /^History/, selected: true }), { key: "ArrowLeft" });
    await screen.findByRole("tab", { name: "Description", selected: true });
    expect(document.activeElement).toBe(tab);
  });

  it("asks again for an old text that could not be loaded", async () => {
    let down = true;
    changed(() => (down ? { status: 500, body: {} } : { before: "Sell\nto a few", after: "Sell\nto all" }));
    fireEvent.click(await screen.findByRole("button", { name: "Show what changed" }));
    const retry = await screen.findByRole("button", { name: "Retry" });
    down = false;
    fireEvent.click(retry);
    expect(await screen.findByText("What changed")).toBeTruthy();
    expect(screen.queryByText(/Could not load/)).toBeNull();
  });

  it("forgets the old text once the editor is cancelled", async () => {
    changed("Sell\nto all");
    fireEvent.click(await screen.findByRole("button", { name: "Show what changed" }));
    fireEvent.click(await screen.findByRole("button", { name: "Restore the old text" }));
    fireEvent.click(await screen.findByRole("button", { name: "Cancel" }));
    fireEvent.click(screen.getByRole("button", { name: "Edit description" }));
    expect(screen.getByRole<HTMLTextAreaElement>("textbox", { name: "Description" }).value).toBe("Sell\nto all");
    expect(screen.queryByText(/This is the old text/)).toBeNull();
  });

  it("does not replace a text being typed with an old one", async () => {
    changed("Sell\nto all");
    fireEvent.click(await screen.findByRole("tab", { name: "Description" }));
    fireEvent.click(screen.getByRole("button", { name: "Edit description" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Description" }), { target: { value: "Mine" } });
    fireEvent.click(screen.getByRole("tab", { name: /^History/ }));
    fireEvent.click(await screen.findByRole("button", { name: "Show what changed" }));
    const restore = await screen.findByRole<HTMLButtonElement>("button", { name: "Restore the old text" });
    expect(restore.disabled).toBe(true);
    expect(screen.getByText("Save or cancel your edit of the description first.")).toBeTruthy();
  });

  it("shows the old text alone when what came after it was not kept", async () => {
    changed(null);
    fireEvent.click(await screen.findByRole("button", { name: "Show what changed" }));
    expect(await screen.findByText("The text after this change was not kept.")).toBeTruthy();
    expect(screen.getByText(/to a few/)).toBeTruthy();
    expect(screen.queryByText("What changed")).toBeNull();
  });

  it("shows what the project is, its description in markdown, and adds a task to it", async () => {
    open("A **new** site");
    expect(await screen.findByRole("heading", { name: "Overview", level: 1 })).toBeTruthy();
    expect(screen.getByRole("link", { name: "Website" })).toBeTruthy();
    const about = screen.getByRole("tabpanel", { name: "Description" });
    expect(within(about).getByText("new").tagName).toBe("STRONG");
    // n follows it (app/Shortcuts.tsx): a task added from here starts in the project.
    const add = screen.getByRole("link", { name: "Add task" });
    expect(add.getAttribute("href")).toBe("/tasks/new?project=3");
    expect(add.getAttribute("aria-keyshortcuts")).toBe("n");
    // The overdue number opens the project's list of those tasks, not this page.
    const overdue = await screen.findByRole("link", { name: /Overdue/ });
    expect(overdue.getAttribute("href")).toBe("/projects/3/tasks?overdue=true");
    // Its settings and its tasks are in the sidebar.
    expect(screen.queryByLabelText("More actions")).toBeNull();
    expect(screen.queryByRole("link", { name: "Tasks" })).toBeNull();
  });

  /** The page of a project whose description a PATCH changes, or refuses once with `conflict`. */
  function editable(description: string, conflict?: Partial<Project>) {
    let project = makeProject({ id: 3, name: "Website", description, version: 4 });
    let refuse = conflict;
    return fakeApi({
      "GET /api/projects/3": () => project,
      "GET /api/projects/4": () => makeProject({ id: 4, name: "Shop", description: "Of the shop" }),
      "GET /api/stats": () => stats,
      "PATCH /api/projects/3": ({ body }) => {
        if (refuse) {
          project = { ...project, ...refuse };
          refuse = undefined;
          return { status: 409, body: { code: "version_conflict", current: project } };
        }
        return { body: (project = { ...project, ...(body as object), version: project.version + 1 }) };
      },
    });
  }
  const show = () =>
    renderApp(
      <>
        <Link to="/projects/4">Shop</Link>
        <Routes>
          <Route path="/projects/:projectId" element={<ProjectOverviewPage />} />
        </Routes>
      </>,
      { route: "/projects/3", path: "*" },
    );
  const saved = (calls: ReturnType<typeof fakeApi>) => calls.filter((c) => c.method === "PATCH").map((c) => c.body);

  it("edits the description in place, and sends nothing else", async () => {
    const calls = editable("Old");
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Edit description" }));
    const field = screen.getByRole<HTMLTextAreaElement>("textbox", { name: "Description" });
    expect(field.value).toBe("Old");
    fireEvent.change(field, { target: { value: "A **new** site" } });
    fireEvent.keyDown(field, { key: "Enter", ctrlKey: true });
    expect((await screen.findByText("new")).tagName).toBe("STRONG");
    expect(screen.queryByRole("textbox", { name: "Description" })).toBeNull();
    expect(saved(calls)).toEqual([{ description: "A **new** site", version: 4 }]);
  });

  it("writes the first description from the page", async () => {
    const calls = editable("");
    show();
    fireEvent.click(await screen.findByRole("button", { name: /No description/ }));
    const field = screen.getByRole("textbox", { name: "Description" });
    fireEvent.change(field, { target: { value: "x".repeat(50_001) } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(screen.getByText("At most 50,000 characters: remove 1.")).toBeTruthy();
    fireEvent.change(field, { target: { value: "First" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Description saved")).toBeTruthy();
    expect(saved(calls)).toEqual([{ description: "First", version: 4 }]);
  });

  it("keeps what I typed when someone else changed the project, shows theirs, and replaces it on a second save", async () => {
    const calls = editable("Old", { description: "Their text", version: 9 });
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Edit description" }));
    const field = screen.getByRole<HTMLTextAreaElement>("textbox", { name: "Description" });
    fireEvent.change(field, { target: { value: "Mine" } });
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    const alert = await screen.findByText("Someone else changed this project while you were editing.");
    expect(alert.parentElement?.textContent).toContain("Theirs: Their text");
    expect(field.value).toBe("Mine");
    fireEvent.click(screen.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("Description saved")).toBeTruthy();
    expect(saved(calls)).toEqual([
      { description: "Mine", version: 4 },
      { description: "Mine", version: 9 },
    ]);
  });

  it("closes the editor on the way to another project", async () => {
    editable("Old");
    show();
    fireEvent.click(await screen.findByRole("button", { name: "Edit description" }));
    fireEvent.click(screen.getByRole("link", { name: "Shop" }));
    expect(await screen.findByText("Of the shop")).toBeTruthy();
    expect(screen.queryByRole("textbox", { name: "Description" })).toBeNull();
  });

  it("sends an old link to the project's list, with its view or filters, on to that list", async () => {
    open("", "/projects/3?view=board&q=plan");
    expect((await screen.findByTestId("landed")).textContent).toBe("/projects/3/tasks?view=board&q=plan");
  });

  it("says since when the project's agents are paused", async () => {
    fakeApi({
      "GET /api/projects/3": () => makeProject({ id: 3, agents_paused_at: "2026-12-18T09:30:00+00:00" }),
      "GET /api/stats": () => stats,
    });
    show();
    expect((await screen.findByText(/Agents paused since/)).textContent).toMatch(/Dec 18|18 Dec/);
  });
});
