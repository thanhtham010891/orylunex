import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { CONFLICT_TEXT } from "../../shared/api/errors";
import { fakeApi, renderApp } from "../../shared/test/render";
import { AgentList } from "./AgentList";
import type { Agent } from "./types";

const DEV: Agent = {
  id: "act_7f3k9q2x",
  actor_id: 2,
  name: "dev-bot",
  projects: [],
  disabled: false,
  made_by_project: null,
  created_at: "2026-12-01T00:00:00+00:00",
  version: 3,
};
const PROJECTS = [{ id: 1, name: "Web" }];

function open(routes: Parameters<typeof fakeApi>[0]) {
  const calls = fakeApi({ "GET /api/agents": () => [DEV], ...routes });
  renderApp(<AgentList projects={PROJECTS} adding={false} onAddingDone={() => undefined} />);
  return calls;
}

describe("AgentList: every change carries the version of the agent it was asked on", () => {
  it("sends the version with a disable and a new token", async () => {
    const calls = open({
      "POST /api/agents/act_7f3k9q2x/disable": () => ({ ...DEV, disabled: true, version: 4 }),
      "POST /api/agents/act_7f3k9q2x/token": () => ({
        agent: DEV,
        token: "oryl_new",
        settings: { stdio: { command: "orylunex", args: [], env: {} }, http: null },
      }),
    });
    const card = await screen.findByRole("listitem", { name: "dev-bot" });
    fireEvent.click(within(card).getByRole("button", { name: "Disable" }));
    await waitFor(() => expect(calls.some((c) => c.path.endsWith("/disable"))).toBe(true));
    fireEvent.click(within(card).getByRole("button", { name: "New token" }));
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    fireEvent.click(within(card).getByRole("button", { name: "New token" }));
    fireEvent.click(screen.getByRole("button", { name: "Make a new token" }));
    await screen.findByRole("dialog", { name: "Token of dev-bot" });
    expect(calls.filter((c) => c.method === "POST").map((c) => [c.path, c.body])).toEqual([
      ["/api/agents/act_7f3k9q2x/disable", { version: 3 }],
      ["/api/agents/act_7f3k9q2x/token", { version: 3 }],
    ]);
  });

  it("shows a new token as soon as it is there, whatever the lists take", async () => {
    open({
      "POST /api/agents/act_7f3k9q2x/token": () => ({
        agent: DEV,
        token: "oryl_new",
        settings: { stdio: { command: "orylunex", args: [], env: {} }, http: null },
      }),
    });
    const card = await screen.findByRole("listitem", { name: "dev-bot" });
    const answered = globalThis.fetch;
    vi.stubGlobal("fetch", (path: string, init: RequestInit = {}) =>
      init.method === "POST" ? answered(path, init) : new Promise(() => {}),
    );
    fireEvent.click(within(card).getByRole("button", { name: "New token" }));
    fireEvent.click(screen.getByRole("button", { name: "Make a new token" }));
    expect(await screen.findByLabelText<HTMLInputElement>("Token")).toHaveProperty("value", "oryl_new");
  });

  it("shows the projects someone saved meanwhile, and saves on top of them the second time", async () => {
    const theirs: Agent = { ...DEV, projects: [{ project_id: 1, role: "pm", specialty: null }], version: 4 };
    let tries = 0;
    const calls = open({
      "PUT /api/agents/act_7f3k9q2x/access": ({ body }) =>
        ++tries === 1
          ? { status: 409, body: { detail: "changed", code: "version_conflict", current: theirs } }
          : { ...theirs, ...(body as object), version: 5 },
    });
    const card = await screen.findByRole("listitem", { name: "dev-bot" });
    fireEvent.click(within(card).getByRole("button", { name: "Edit projects" }));
    const form = within(card).getByRole("form", { name: "Projects of dev-bot" });
    fireEvent.click(within(form).getByRole("button", { name: "Add a project" }));
    fireEvent.change(within(form).getByLabelText("Project"), { target: { value: "1" } });
    fireEvent.change(within(form).getByLabelText("Role in the project"), { target: { value: "viewer" } });
    fireEvent.click(within(form).getByRole("button", { name: "Save projects" }));
    expect((await within(form).findByRole("alert")).textContent).toBe(CONFLICT_TEXT);
    expect(within(form).getByLabelText<HTMLSelectElement>("Role in the project").value).toBe("pm");
    fireEvent.click(within(form).getByRole("button", { name: "Save projects" }));
    await waitFor(() => expect(tries).toBe(2));
    expect(calls.filter((c) => c.method === "PUT").map((c) => c.body)).toEqual([
      { projects: [{ project_id: 1, role: "viewer", specialty: null }], version: 3 },
      { projects: [{ project_id: 1, role: "pm", specialty: null }], version: 4 },
    ]);
  });

  it("saves a specialty with the role, and shows it beside the role", async () => {
    let saved = DEV;
    const calls = open({
      "GET /api/agents": () => [saved],
      "PUT /api/agents/act_7f3k9q2x/access": ({ body }) => (saved = { ...DEV, ...(body as object), version: 4 }),
    });
    const card = await screen.findByRole("listitem", { name: "dev-bot" });
    fireEvent.click(within(card).getByRole("button", { name: "Edit projects" }));
    const form = within(card).getByRole("form", { name: "Projects of dev-bot" });
    fireEvent.click(within(form).getByRole("button", { name: "Add a project" }));
    fireEvent.change(within(form).getByLabelText("Project"), { target: { value: "1" } });
    const specialty = within(form).getByLabelText<HTMLInputElement>("Specialty in the project");
    expect(specialty.maxLength).toBe(20);
    fireEvent.change(specialty, { target: { value: "  frontend " } });
    fireEvent.click(within(form).getByRole("button", { name: "Save projects" }));
    expect(await within(card).findByText(/\(frontend\) in Web/)).toBeTruthy();
    expect(calls.filter((c) => c.method === "PUT").map((c) => c.body)).toEqual([
      { projects: [{ project_id: 1, role: "developer", specialty: "frontend" }], version: 3 },
    ]);
  });

  it("shows who is a project's PM beside its row, and the refusal of a second PM", async () => {
    const lead: Agent = {
      ...DEV,
      id: "act_pm000001",
      actor_id: 3,
      name: "lead-bot",
      projects: [{ project_id: 1, role: "pm", specialty: null }],
    };
    const refusal = "Project WEB already has a PM: lead-bot. Make that agent something else first.";
    fakeApi({
      "GET /api/agents": () => [DEV, lead],
      "PUT /api/agents/act_7f3k9q2x/access": () => ({
        status: 409,
        body: { detail: "server text", code: "one_pm", project: "WEB", pm: "lead-bot" },
      }),
    });
    renderApp(<AgentList projects={PROJECTS} adding={false} onAddingDone={() => undefined} />);
    const card = await screen.findByRole("listitem", { name: "dev-bot" });
    fireEvent.click(within(card).getByRole("button", { name: "Edit projects" }));
    const form = within(card).getByRole("form", { name: "Projects of dev-bot" });
    fireEvent.click(within(form).getByRole("button", { name: "Add a project" }));
    expect(within(form).queryByText(/PM:/)).toBeNull();
    fireEvent.change(within(form).getByLabelText("Project"), { target: { value: "1" } });
    expect(within(form).getByText("PM: lead-bot")).toBeTruthy();
    fireEvent.change(within(form).getByLabelText("Role in the project"), { target: { value: "pm" } });
    fireEvent.click(within(form).getByRole("button", { name: "Save projects" }));
    expect((await within(form).findByRole("alert")).textContent).toBe(refusal);
  });

  it("does not name the agent itself as the PM of its own project", async () => {
    const pm: Agent = { ...DEV, projects: [{ project_id: 1, role: "pm", specialty: null }] };
    fakeApi({ "GET /api/agents": () => [pm] });
    renderApp(<AgentList projects={PROJECTS} adding={false} onAddingDone={() => undefined} />);
    const card = await screen.findByRole("listitem", { name: "dev-bot" });
    fireEvent.click(within(card).getByRole("button", { name: "Edit projects" }));
    expect(within(card).queryByText(/PM:/)).toBeNull();
  });
});

describe("AgentList: the teammates a project manager made", () => {
  it("are not listed, as they have no token: it says where they are", async () => {
    open({
      "GET /api/agents": () => [DEV, { ...DEV, id: "act_mate", actor_id: 5, name: "web-1", made_by_project: 1 }],
    });
    expect(await screen.findByRole("listitem", { name: "dev-bot" })).toBeTruthy();
    expect(screen.queryByRole("listitem", { name: "web-1" })).toBeNull();
    expect(screen.getByText(/^1 teammate made by a project manager/)).toBeTruthy();
  });
});
