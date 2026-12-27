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
const PROJECTS = [
  { id: 1, name: "Web" },
  { id: 2, name: "API" },
];

function open(routes: Parameters<typeof fakeApi>[0]) {
  const calls = fakeApi({ "GET /api/agents": () => [DEV], ...routes });
  renderApp(<AgentList projects={PROJECTS} adding={false} onAddingDone={() => undefined} />);
  return calls;
}

/** Its card with the form of its projects open. */
async function edit(agent: Agent, routes: Parameters<typeof fakeApi>[0] = {}) {
  const calls = open({ "GET /api/agents": () => [agent], ...routes });
  const card = await screen.findByRole("listitem", { name: agent.name });
  fireEvent.click(within(card).getByRole("button", { name: "Edit projects" }));
  return { calls, card, form: within(card).getByRole("form", { name: `Projects of ${agent.name}` }) };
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
    const theirs: Agent = { ...DEV, projects: [{ project_id: 2, role: "pm", specialty: null }], version: 4 };
    let tries = 0;
    const { calls, form } = await edit(DEV, {
      "PUT /api/agents/act_7f3k9q2x/access": ({ body }) =>
        ++tries === 1
          ? { status: 409, body: { detail: "changed", code: "version_conflict", current: theirs } }
          : { ...theirs, ...(body as object), version: 5 },
    });
    fireEvent.click(within(form).getByRole("button", { name: "Add a project" }));
    fireEvent.change(within(form).getByLabelText("Project"), { target: { value: "1" } });
    fireEvent.click(within(form).getByRole("button", { name: "Save projects" }));
    expect((await within(form).findByRole("alert")).textContent).toBe(CONFLICT_TEXT);
    expect(within(form).getByLabelText<HTMLSelectElement>("Project").value).toBe("2");
    fireEvent.click(within(form).getByRole("button", { name: "Save projects" }));
    await waitFor(() => expect(tries).toBe(2));
    expect(calls.filter((c) => c.method === "PUT").map((c) => c.body)).toEqual([
      { projects: [{ project_id: 1, role: "pm" }], version: 3 },
      { projects: [{ project_id: 2, role: "pm" }], version: 4 },
    ]);
  });

  it("keeps it a teammate where a PM has it, unless it becomes the PM there", async () => {
    const helps: Agent = {
      ...DEV,
      projects: [
        { project_id: 1, role: "teammate", specialty: "api" },
        { project_id: 2, role: "teammate", specialty: null },
      ],
    };
    const { calls, form, card } = await edit(helps, { "PUT /api/agents/act_7f3k9q2x/access": () => helps });
    expect(within(form).queryByLabelText("Project")).toBeNull();
    fireEvent.click(within(form).getByRole("button", { name: "Add a project" }));
    fireEvent.change(within(form).getByLabelText("Project"), { target: { value: "2" } });
    fireEvent.click(within(form).getByRole("button", { name: "Save projects" }));
    expect(await within(card).findByText("Teammate (api) in Web")).toBeTruthy();
    expect(calls.find((c) => c.method === "PUT")?.body).toEqual({
      projects: [
        { project_id: 2, role: "pm" },
        { project_id: 1, role: "teammate" },
      ],
      version: 3,
    });
  });

  it("names the PM of a project another agent leads, which cannot be chosen, and shows a refusal", async () => {
    const lead: Agent = {
      ...DEV,
      id: "act_pm000001",
      actor_id: 3,
      name: "lead-bot",
      projects: [{ project_id: 1, role: "pm", specialty: null }],
    };
    const { form } = await edit(DEV, {
      "GET /api/agents": () => [DEV, lead],
      // Someone made one meanwhile.
      "PUT /api/agents/act_7f3k9q2x/access": () => ({
        status: 409,
        body: { detail: "server text", code: "one_pm", project: "API", pm: "api-bot" },
      }),
    });
    fireEvent.click(within(form).getByRole("button", { name: "Add a project" }));
    const taken = within(form).getByRole<HTMLOptionElement>("option", { name: "Web (PM: lead-bot)" });
    expect(taken.disabled).toBe(true);
    expect(within(form).getByRole<HTMLOptionElement>("option", { name: "API" }).disabled).toBe(false);
    fireEvent.change(within(form).getByLabelText("Project"), { target: { value: "2" } });
    fireEvent.click(within(form).getByRole("button", { name: "Save projects" }));
    expect((await within(form).findByRole("alert")).textContent).toBe(
      "Project API already has a PM: api-bot. Take that agent out of the project first.",
    );
  });

  it("does not name the agent itself as the PM of its own project", async () => {
    const { form } = await edit({ ...DEV, projects: [{ project_id: 1, role: "pm", specialty: null }] });
    expect(within(form).getByRole("option", { name: "Web" })).toBeTruthy();
  });
});

describe("AgentList: an agent that leads no project", () => {
  it("is said to open none with its token; only a teammate is offered no new one", async () => {
    const teammate: Agent = {
      ...DEV,
      id: "act_old00001",
      name: "old-bot",
      projects: [{ project_id: 1, role: "teammate", specialty: null }],
    };
    const lead: Agent = {
      ...DEV,
      id: "act_pm000001",
      name: "lead-bot",
      projects: [...teammate.projects, { project_id: 2, role: "pm", specialty: null }],
    };
    open({ "GET /api/agents": () => [DEV, teammate, lead] });
    const row = async (name: string) => within(await screen.findByRole("listitem", { name }));
    const opensNone = /^Its token opens no project/;
    expect((await row("dev-bot")).getByText(opensNone)).toBeTruthy();
    expect((await row("dev-bot")).getByRole("button", { name: "New token" })).toBeTruthy();
    expect((await row("old-bot")).getByText(opensNone)).toBeTruthy();
    expect((await row("old-bot")).queryByRole("button", { name: "New token" })).toBeNull();
    expect((await row("lead-bot")).queryByText(opensNone)).toBeNull();
    expect((await row("lead-bot")).getByRole("button", { name: "New token" })).toBeTruthy();
  });
});

describe("AgentList: the teammates a project manager made", () => {
  it("are not listed, as they have no token: it says where they are", async () => {
    open({
      "GET /api/agents": () => [
        DEV,
        {
          ...DEV,
          id: "act_mate",
          actor_id: 5,
          name: "web-1",
          made_by_project: 1,
          projects: [{ project_id: 1, role: "teammate", specialty: null }],
        },
        // Dismissed: kept for the history only.
        { ...DEV, id: "act_gone", actor_id: 6, name: "api-1", made_by_project: 1 },
      ],
    });
    expect(await screen.findByRole("listitem", { name: "dev-bot" })).toBeTruthy();
    expect(screen.queryByRole("listitem", { name: "web-1" })).toBeNull();
    expect(screen.getByText(/^1 teammate made by a project manager/)).toBeTruthy();
  });
});
