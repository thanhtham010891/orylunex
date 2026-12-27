import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Link, Route, Routes, useLocation } from "react-router";
import { describe, expect, it } from "vitest";
import type { Project } from "../../features/projects";
import { makeProject } from "../../features/projects/testing";
import { fakeApi, renderApp } from "../../shared/test/render";
import { ProjectOverviewPage } from "./ProjectOverviewPage";

const stats = { total: 4, open: 2, in_progress: 1, pending: 0, done: 1, overdue: 1, percent_done: 25 };

const change = (id: number, from: number, to: number, actor: string | null) => ({
  id,
  project_id: 3,
  type: "brief_changed",
  changes: { description: { from, to } },
  created_at: "2026-12-20T09:00:00Z",
  via: null,
  actor: actor ? { id: 1, name: actor, kind: "human" } : null,
});

const pause = (id: number, type: "agents_paused" | "agents_resumed", actor: string) => ({
  ...change(id, 0, 0, actor),
  type,
  changes: {},
});

function open(
  description: string,
  route = "/projects/3",
  changes: (ReturnType<typeof change> | ReturnType<typeof pause>)[] = [],
) {
  fakeApi({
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
      pause(4, "agents_resumed", "Lan"),
      change(3, 7, 4, "Minh"),
      pause(2, "agents_paused", "Mai"),
      change(1, 0, 7, "Minh"),
    ]);
    fireEvent.click(await screen.findByRole("tab", { name: /^History/ }));
    await screen.findByText("Paused the agents");
    const entries = within(screen.getByRole("tabpanel", { name: /^History/ })).getAllByRole("listitem");
    const read = [
      /^Let the agents work again.* by Lan$/,
      /^Changed the description.* by Minh$/,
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

  it("shows what the project is, its description in markdown, and adds a task to it", async () => {
    open("A **new** site");
    expect(await screen.findByRole("heading", { name: "Website", level: 1 })).toBeTruthy();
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
