import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it } from "vitest";
import { fakeApi, renderApp, type Call } from "../../shared/test/render";
import { AgentsPage } from "./AgentsPage";

interface AgentState {
  id: string;
  actor_id: number;
  name: string;
  projects: { project_id: number; role: string }[];
  disabled: boolean;
  made_by_project: number | null;
  created_at: string;
  version: number;
}

const DEV: AgentState = {
  id: "act_7f3k9q2x",
  actor_id: 2,
  name: "dev-bot",
  projects: [{ project_id: 1, role: "pm" }],
  disabled: false,
  made_by_project: null,
  created_at: "2026-12-01T00:00:00+00:00",
  version: 1,
};

const PROJECTS = [
  { id: 1, name: "Web" },
  { id: 2, name: "API" },
];

const settingsOf = (agent: AgentState) => ({
  stdio: {
    command: "/usr/local/bin/orylunex",
    args: ["--db", "/data/orylunex.db", "mcp", "--as", agent.id],
    env: { ORYLUNEX_TOKEN: "oryl_secret" },
  },
  http:
    agent.id === "act_7f3k9q2x"
      ? {
          type: "http",
          url: "http://10.8.0.1:8765/mcp",
          headers: { "X-Orylunex-Agent": agent.id, Authorization: "Bearer oryl_new" },
        }
      : null,
});

let agents: AgentState[];
let calls: Call[];

function open() {
  calls = fakeApi({
    "GET /api/agents": () => agents,
    "GET /api/projects": () => PROJECTS,
    "POST /api/agents": ({ body }) => {
      const b = body as { name: string; projects: AgentState["projects"] };
      if (b.name === "taken")
        return { status: 409, body: { detail: "'taken' is already the name of an actor", code: "actor_name_taken" } };
      const agent = { ...DEV, id: "act_00000002", actor_id: 3, ...b };
      agents = [...agents, agent];
      return { status: 201, body: { agent, token: "oryl_secret", settings: settingsOf(agent) } };
    },
    "PUT /api/agents/act_7f3k9q2x/access": ({ body }) => {
      agents = agents.map((a) => (a.id === DEV.id ? { ...a, ...(body as object) } : a));
      return agents[0];
    },
    "POST /api/agents/act_7f3k9q2x/token": () => ({ agent: DEV, token: "oryl_new", settings: settingsOf(DEV) }),
    "POST /api/agents/act_7f3k9q2x/disable": () => {
      agents = agents.map((a) => ({ ...a, disabled: true }));
      return agents[0];
    },
    "DELETE /api/agents/act_7f3k9q2x": () => ({
      status: 409,
      body: { detail: "dev-bot has done some work: disable it instead", code: "agent_has_work" },
    }),
  });
  renderApp(<AgentsPage />, { route: "/settings/agents" });
}

beforeEach(() => {
  agents = [DEV];
});

describe("AgentsPage", () => {
  it("lists each agent with its id and its projects, by their names", async () => {
    open();
    const card = await screen.findByRole("listitem", { name: "dev-bot" });
    expect(within(card).getByText("act_7f3k9q2x")).toBeTruthy();
    const projects = within(card).getByRole("list", { name: "Projects" });
    expect(
      within(projects)
        .getAllByRole("listitem")
        .map((li) => li.textContent),
    ).toEqual(["Project manager in Web"]);
    expect(within(card).queryByText(/organization/)).toBeNull();
    expect(screen.getByRole("link", { name: "Agents" }).getAttribute("aria-current")).toBe("page");
  });

  it("adds an agent and shows its token once, with the settings to connect", async () => {
    open();
    await screen.findByRole("listitem", { name: "dev-bot" });
    fireEvent.click(screen.getByRole("button", { name: "Add agent" }));
    const form = screen.getByRole("form", { name: "New agent" });
    fireEvent.change(within(form).getByLabelText(/Name/), { target: { value: "qa-bot" } });
    expect(within(form).queryByLabelText("Role in the organization")).toBeNull();
    fireEvent.click(within(form).getByRole("button", { name: "Add a project" }));
    fireEvent.click(within(form).getByRole("button", { name: "Add agent" }));
    await waitFor(() =>
      expect(within(form).getByRole("alert").textContent).toBe("Choose a project on each row, or take the row away"),
    );
    fireEvent.change(within(form).getByLabelText("Project"), { target: { value: "2" } });
    fireEvent.change(within(form).getByLabelText("Role in the project"), { target: { value: "tester" } });
    fireEvent.click(within(form).getByRole("button", { name: "Add agent" }));
    const dialog = await screen.findByRole("dialog", { name: "Token of qa-bot" });
    expect(within(dialog).getByLabelText<HTMLInputElement>("Token").value).toBe("oryl_secret");
    expect(within(dialog).getByLabelText("Settings of the agent's MCP client").textContent).toContain('"--as"');
    expect(within(dialog).queryByLabelText("Settings over HTTP")).toBeNull();
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({
      name: "qa-bot",
      projects: [{ project_id: 2, role: "tester", specialty: null }],
    });
    fireEvent.click(within(dialog).getByRole("button", { name: "Done" }));
    expect(await screen.findByRole("listitem", { name: "qa-bot" })).toBeTruthy();
    expect(screen.queryByText("oryl_secret")).toBeNull();
  });

  it("says why an agent is refused, in the form", async () => {
    open();
    await screen.findByRole("listitem", { name: "dev-bot" });
    fireEvent.click(screen.getByRole("button", { name: "Add agent" }));
    const form = screen.getByRole("form", { name: "New agent" });
    fireEvent.change(within(form).getByLabelText(/Name/), { target: { value: "taken" } });
    fireEvent.click(within(form).getByRole("button", { name: "Add agent" }));
    expect((await within(form).findByRole("alert")).textContent).toContain("This name is taken");
  });

  it("changes the projects: a project's row can be taken away, and it may be left in none", async () => {
    open();
    const card = await screen.findByRole("listitem", { name: "dev-bot" });
    fireEvent.click(within(card).getByRole("button", { name: "Edit projects" }));
    const form = within(card).getByRole("form", { name: "Projects of dev-bot" });
    fireEvent.click(within(form).getByRole("button", { name: "Take it out of this project" }));
    fireEvent.click(within(form).getByRole("button", { name: "Save projects" }));
    await waitFor(() => expect(within(card).getByText("In no project yet")).toBeTruthy());
    expect(calls.find((c) => c.method === "PUT")?.body).toEqual({ projects: [], version: 1 });
  });

  it("gives a new token after asking, disables, and says why a working agent is not deleted", async () => {
    open();
    const card = await screen.findByRole("listitem", { name: "dev-bot" });
    fireEvent.click(within(card).getByRole("button", { name: "New token" }));
    fireEvent.click(screen.getByRole("button", { name: "Make a new token" }));
    const dialog = await screen.findByRole("dialog", { name: "Token of dev-bot" });
    expect(within(dialog).getByLabelText<HTMLInputElement>("Token").value).toBe("oryl_new");
    expect(within(dialog).getByLabelText("Settings over HTTP").textContent).toContain('"X-Orylunex-Agent"');
    fireEvent.click(within(dialog).getByRole("button", { name: "Done" }));
    fireEvent.click(within(card).getByRole("button", { name: "Disable" }));
    expect(await within(card).findByText("Disabled")).toBeTruthy();
    fireEvent.click(within(card).getByRole("button", { name: "Delete" }));
    fireEvent.click(
      within(screen.getByRole("dialog", { name: "Delete dev-bot?" })).getByRole("button", { name: "Delete" }),
    );
    expect(await screen.findByText("It did some work, which keeps its name: disable it instead.")).toBeTruthy();
  });
});

describe("AgentsPage without the projects", () => {
  it("says the projects could not be loaded, rather than show roles it cannot name", async () => {
    agents = [DEV];
    fakeApi({ "GET /api/agents": () => agents, "GET /api/projects": () => ({ status: 500, body: {} }) });
    renderApp(<AgentsPage />, { route: "/settings/agents" });
    expect(await screen.findByText(/could not/i)).toBeTruthy();
    expect(screen.queryByRole("listitem", { name: "dev-bot" })).toBeNull();
  });
});
