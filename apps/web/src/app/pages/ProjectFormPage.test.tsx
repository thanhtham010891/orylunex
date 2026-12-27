import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Link, Route, Routes } from "react-router";
import { describe, expect, it } from "vitest";
import { makeSession } from "../../features/account/testing";
import { makeProject } from "../../features/projects/testing";
import { keys } from "../../shared/api/keys";
import { fakeApi, renderApp } from "../../shared/test/render";
import { EditProjectPage, NewProjectPage } from "./ProjectFormPage";

const TEAM = {
  lead: { id: 9, name: "lead-bot", disabled: false },
  teammates: [],
  max_teammates: 6,
  models: ["opus", "sonnet"],
  made: 0,
  max_made: 50,
  version: 3,
};

describe("ProjectFormPage", () => {
  it("creates a project and opens it", async () => {
    const calls = fakeApi({
      "POST /api/projects": ({ body }) => ({ status: 201, body: makeProject({ id: 9, ...(body as object) }) }),
    });
    renderApp(<NewProjectPage />, { route: "/projects/new", path: "/projects/new" });
    fireEvent.change(screen.getByLabelText(/^Name/), { target: { value: "Website" } });
    fireEvent.click(screen.getByRole("button", { name: "Create project" }));
    expect((await screen.findByTestId("landed")).textContent).toBe("/projects/9");
    expect(calls.find((c) => c.method === "POST")?.body).toMatchObject({ name: "Website" });
  });

  it("saves an edit with the project's version", async () => {
    const calls = fakeApi({
      "GET /api/projects/1": () => ({ body: makeProject({ version: 3 }) }),
      "PATCH /api/projects/1": ({ body }) => ({ body: makeProject({ ...(body as object), version: 4 }) }),
    });
    renderApp(<EditProjectPage />, { route: "/projects/1/edit", path: "/projects/:projectId/edit" });
    const form = await screen.findByRole("form", { name: "Project settings" });
    fireEvent.change(within(form).getByLabelText(/^Name/), { target: { value: "Dev team" } });
    fireEvent.click(within(form).getByRole("button", { name: "Save changes" }));
    await waitFor(() =>
      expect(calls.find((c) => c.method === "PATCH")?.body).toMatchObject({ name: "Dev team", version: 3 }),
    );
  });

  it("asks before leaving with statuses that are not saved", async () => {
    fakeApi({ "GET /api/projects/1": () => ({ body: makeProject() }) });
    renderApp(<EditProjectPage />, { route: "/projects/1/edit", path: "/projects/:projectId/edit" });
    const name = await screen.findByDisplayValue("Review");
    fireEvent.change(name, { target: { value: "Code review" } });
    fireEvent.click(screen.getByRole("link", { name: "Cancel" }));
    expect(screen.queryByTestId("landed")).toBeNull();
    expect(screen.getByRole("button", { name: "Leave" })).toBeTruthy();
    // A change taken back, spaces aside, is not a change.
    fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
    fireEvent.change(name, { target: { value: "Review " } });
    fireEvent.click(screen.getByRole("link", { name: "Cancel" }));
    expect(screen.getByTestId("landed")).toBeTruthy();
  });

  it("saves the project after its statuses, without a conflict with its own change", async () => {
    let project = makeProject({ version: 3 });
    const calls = fakeApi({
      "GET /api/projects/1": () => ({ body: project }),
      "PUT /api/projects/1/statuses": () => ({ body: (project = { ...project, version: 4 }) }),
      "PATCH /api/projects/1": ({ body }) => ({ body: (project = { ...project, ...(body as object), version: 5 }) }),
    });
    renderApp(<EditProjectPage />, { route: "/projects/1/edit", path: "/projects/:projectId/edit" });
    fireEvent.change(await screen.findByLabelText(/^Name/, { selector: "#name" }), { target: { value: "Dev team" } });
    fireEvent.change(screen.getByDisplayValue("Review"), { target: { value: "Code review" } });
    project = { ...project, statuses: project.statuses.map((s) => (s.id === 5 ? { ...s, name: "Code review" } : s)) };
    fireEvent.click(screen.getByRole("button", { name: "Save statuses" }));
    expect(await screen.findByText("Statuses saved")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect((await screen.findByTestId("landed")).textContent).toBe("/projects/1");
    expect(calls.find((c) => c.method === "PATCH")?.body).toMatchObject({ name: "Dev team", version: 4 });
  });

  it("stays on the page after saving the project while its statuses are not saved, and keeps them", async () => {
    let project = makeProject({ version: 3 });
    const calls = fakeApi({
      "GET /api/projects/1": () => ({ body: project }),
      "PATCH /api/projects/1": ({ body }) => ({ body: (project = { ...project, ...(body as object), version: 4 }) }),
      "PUT /api/projects/1/statuses": ({ body }) => {
        const { statuses } = body as { statuses: object[] };
        project = {
          ...project,
          version: 5,
          statuses: project.statuses.map((s, i) => ({ ...s, ...statuses[i] })),
        };
        return { body: project };
      },
    });
    renderApp(<EditProjectPage />, { route: "/projects/1/edit", path: "/projects/:projectId/edit" });
    fireEvent.change(await screen.findByDisplayValue("Review"), { target: { value: "Code review" } });
    fireEvent.change(screen.getByLabelText(/^Name/, { selector: "#name" }), { target: { value: "Dev team" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    expect(await screen.findByText("Project updated. Its statuses are not saved yet.")).toBeTruthy();
    expect(screen.queryByTestId("landed")).toBeNull();
    expect(screen.getByDisplayValue("Code review")).toBeTruthy();
    // Both parts save on the latest version, then nothing is left to ask about.
    fireEvent.click(screen.getByRole("button", { name: "Save statuses" }));
    expect(await screen.findByText("Statuses saved")).toBeTruthy();
    expect(calls.find((c) => c.method === "PUT")?.body).toMatchObject({ version: 4 });
    fireEvent.click(screen.getByRole("link", { name: "Cancel" }));
    expect(screen.getByTestId("landed").textContent).toBe("/projects/1");
  });

  it("leads back to the project, and leaves its description to the project's page", async () => {
    const calls = fakeApi({
      "GET /api/projects/1": () => ({ body: makeProject({ name: "Website", description: "Kept", version: 3 }) }),
      "PATCH /api/projects/1": ({ body }) => ({ body: makeProject({ ...(body as object), version: 4 }) }),
    });
    renderApp(<EditProjectPage />, { route: "/projects/1/edit", path: "/projects/:projectId/edit" });
    expect(await screen.findByRole("heading", { name: "Settings", level: 1 })).toBeTruthy();
    const crumbs = screen.getByRole("navigation", { name: "Breadcrumb" });
    expect(within(crumbs).getByRole("link", { name: "Website" }).getAttribute("href")).toBe("/projects/1");
    expect(screen.queryByRole("textbox", { name: /^Description/ })).toBeNull();
    fireEvent.change(screen.getByLabelText(/^Name/, { selector: "#name" }), { target: { value: "Shop" } });
    fireEvent.click(screen.getByRole("button", { name: "Save changes" }));
    await screen.findByTestId("landed");
    expect(calls.find((c) => c.method === "PATCH")?.body).not.toHaveProperty("description");
  });

  it("pauses the project's agents, says since when, and resumes them", async () => {
    let project = makeProject({ version: 4 });
    const calls = fakeApi({
      "GET /api/projects/1": () => project,
      "POST /api/projects/1/pause": () =>
        (project = { ...project, agents_paused_at: "2026-12-18T09:30:00+00:00", version: 5 }),
      "POST /api/projects/1/resume": () => (project = { ...project, agents_paused_at: null, version: 6 }),
    });
    renderApp(<EditProjectPage />, { route: "/projects/1/edit", path: "/projects/:projectId/edit" });
    fireEvent.click(await screen.findByRole("button", { name: "Pause agents" }));
    expect((await screen.findByText(/Paused since/)).textContent).toMatch(/Dec 18|18 Dec/);
    fireEvent.click(screen.getByRole("button", { name: "Resume agents" }));
    expect(await screen.findByRole("button", { name: "Pause agents" })).toBeTruthy();
    expect(calls.filter((c) => c.method === "POST").map((c) => [c.path, c.body])).toEqual([
      ["/api/projects/1/pause", { version: 4 }],
      ["/api/projects/1/resume", { version: 5 }],
    ]);
  });

  it("asks before deleting the project", async () => {
    const calls = fakeApi({
      "GET /api/projects/1": () => makeProject(),
      "DELETE /api/projects/1": () => ({ status: 204 }),
    });
    renderApp(<EditProjectPage />, { route: "/projects/1/edit", path: "/projects/:projectId/edit" });
    fireEvent.click(await screen.findByRole("button", { name: "Delete" }));
    expect(calls.filter((c) => c.method === "DELETE")).toEqual([]);
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Delete project" }));
    expect((await screen.findByTestId("landed")).textContent).toBe("/");
    expect(calls.filter((c) => c.method === "DELETE")).toHaveLength(1);
  });

  it("offers to delete the project to an admin only; a member still pauses its agents", async () => {
    const show = async (access: "admin" | "member") => {
      fakeApi({ "GET /api/projects/1": () => makeProject() });
      const { unmount } = renderApp(<EditProjectPage />, {
        route: "/projects/1/edit",
        path: "/projects/:projectId/edit",
        data: [[keys.session, makeSession({ access })]],
      });
      await screen.findByRole("button", { name: "Pause agents" });
      const offered = screen.queryByRole("button", { name: "Delete" }) !== null;
      expect(screen.queryByRole("heading", { name: "Delete this project" }) !== null).toBe(offered);
      unmount();
      return offered;
    };
    expect(await show("admin")).toBe(true);
    expect(await show("member")).toBe(false);
  });

  describe("Start orbit", () => {
    const open = (access: "admin" | "member") => {
      const projects = [makeProject({ id: 3, name: "Website" }), makeProject({ id: 4, name: "Shop" })];
      fakeApi({
        "GET /api/projects": () => projects,
        "GET /api/projects/3": () => projects[0],
        "GET /api/projects/4": () => projects[1],
        "GET /api/agents": () => [],
        "GET /api/projects/3/team": () => TEAM,
        "GET /api/projects/4/team": () => TEAM,
        "GET /api/proposals": () => [],
        "GET /api/agents/settings": () => ({ mcp_url: null }),
      });
      const page = (
        <>
          <Link to="/projects/4/edit">To Shop</Link>
          <Routes>
            <Route path="/projects/:projectId/edit" element={<EditProjectPage />} />
          </Routes>
        </>
      );
      renderApp(page, { route: "/projects/3/edit", path: "*", data: [[keys.session, makeSession({ access })]] });
      return screen.findByText(/is the project manager/);
    };

    it("writes the file of the project's agents, for an admin, and closes when another project is shown", async () => {
      await open("admin");
      fireEvent.click(screen.getByRole("button", { name: "Start orbit" }));
      expect(await screen.findByRole("dialog", { name: "Start orbit for Website" })).toBeTruthy();
      fireEvent.click(screen.getByRole("link", { name: "To Shop" }));
      expect(await screen.findByDisplayValue("Shop")).toBeTruthy();
      expect(screen.queryByRole("dialog")).toBeNull();
    });

    it("is not offered to a member", async () => {
      await open("member");
      expect(screen.queryByRole("button", { name: "Start orbit" })).toBeNull();
    });
  });
});
