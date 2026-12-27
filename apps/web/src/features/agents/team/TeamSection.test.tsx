import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { fakeApi, renderApp, type Routes } from "../../../shared/test/render";
import type { Team } from "../types";
import { TeamSection } from "./TeamSection";

const TEAM: Team = {
  lead: { id: 9, name: "lead-bot", disabled: false },
  teammates: [
    {
      id: 5,
      name: "web-1",
      specialty: "frontend",
      about: "Writes the pages",
      model: "sonnet",
      unfinished: 2,
      disabled: false,
    },
  ],
  max_teammates: 6,
  models: ["opus", "sonnet"],
  made: 3,
  max_made: 50,
  version: 3,
};

function open(team: () => Team, { admin = true, routes = {} }: { admin?: boolean; routes?: Routes } = {}) {
  const calls = fakeApi({ "GET /api/projects/1/team": team, ...routes });
  renderApp(
    <TeamSection
      project={{ id: 1, name: "Website", code: "WEB" }}
      admin={admin}
      start={<button type="button">Start orbit</button>}
      proposals={<p>What waits</p>}
    />,
  );
  return calls;
}
const click = (name: string) => fireEvent.click(screen.getByRole("button", { name }));

describe("TeamSection", () => {
  it("adds the PM of a project that has none, and then offers to start it", async () => {
    let team: Team = { ...TEAM, lead: null, teammates: [] };
    const calls = open(() => team, {
      routes: {
        "POST /api/agents": ({ body }) => {
          team = { ...team, lead: { id: 9, name: (body as { name: string }).name, disabled: false } };
          return { status: 201, body: { agent: {}, token: "oryl_secret", settings: {} } };
        },
      },
    });
    expect(await screen.findByText(/No agent leads this project yet/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Start orbit" })).toBeNull();
    expect(screen.queryByText("Teammates")).toBeNull();
    click("Add PM");
    const name = screen.getByLabelText<HTMLInputElement>(/^Name/);
    expect(name.value).toBe("web-pm");
    fireEvent.change(name, { target: { value: "2 bots" } });
    expect(screen.getByText(/^One word of letters/)).toBeTruthy();
    fireEvent.change(name, { target: { value: "lead-bot" } });
    click("Add PM");
    expect(await screen.findByRole("button", { name: "Start orbit" })).toBeTruthy();
    expect(screen.getByText("lead-bot leads Website")).toBeTruthy();
    expect(screen.queryByText("oryl_secret")).toBeNull();
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({
      name: "lead-bot",
      projects: [{ project_id: 1, role: "pm" }],
    });
  });

  it("says why a PM is refused, and gives up on Cancel", async () => {
    open(() => ({ ...TEAM, lead: null }), {
      routes: { "POST /api/agents": () => ({ status: 409, body: { code: "actor_name_taken", detail: "x" } }) },
    });
    await screen.findByText(/No agent leads/);
    click("Add PM");
    click("Add PM");
    expect((await screen.findByRole("alert")).textContent).toContain("This name is taken");
    click("Cancel");
    expect(screen.queryByRole("form", { name: "Add PM" })).toBeNull();
  });

  it("lists the teammates, and dismisses one after asking", async () => {
    let team = TEAM;
    const calls = open(() => team, {
      routes: {
        "DELETE /api/projects/1/team/5": () => {
          team = { ...TEAM, teammates: [] };
          return { status: 204 };
        },
      },
    });
    const row = await screen.findByRole("listitem", { name: "web-1" });
    expect(row.textContent).toBe("web-1frontendsonnet2 unfinished tasksWrites the pagesDismiss");
    expect(screen.getByText("What waits")).toBeTruthy();
    click("Dismiss web-1");
    const dialog = screen.getByRole("dialog", { name: "Dismiss web-1?" });
    expect(dialog.textContent).toContain("Its unfinished tasks go to lead-bot.");
    fireEvent.click(within(dialog).getByRole("button", { name: "Cancel" }));
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);
    click("Dismiss web-1");
    fireEvent.click(within(dialog).getByRole("button", { name: "Dismiss" }));
    expect(await screen.findByText("web-1 left the team")).toBeTruthy();
    expect(await screen.findByText(/^None yet/)).toBeTruthy();
  });

  it("says who is disabled, and does not count it among those at work", async () => {
    const [web] = TEAM.teammates;
    const teammates = [
      ...TEAM.teammates,
      { ...web, id: 6, name: "api-1", disabled: true } as Team["teammates"][number],
    ];
    open(() => ({ ...TEAM, teammates }));
    expect((await screen.findByRole("listitem", { name: "api-1" })).textContent).toContain("Disabled");
    expect(screen.getByRole("listitem", { name: "web-1" }).textContent).not.toContain("Disabled");
    expect(screen.getByRole("heading", { name: "Teammates 1 of 6" })).toBeTruthy();
  });

  it("changes the limits with the version of the project, and only to ones the server takes", async () => {
    let team = TEAM;
    const calls = open(() => team, {
      routes: {
        "PUT /api/projects/1/team/limits": ({ body }) => (team = { ...team, ...(body as object), version: 4 }),
      },
    });
    const max = await screen.findByLabelText("Teammates at once");
    expect(screen.queryByRole("button", { name: "Save limits" })).toBeNull();
    fireEvent.change(max, { target: { value: "21" } });
    expect(screen.getByText("From 1 to 20 teammates")).toBeTruthy();
    fireEvent.change(max, { target: { value: "4" } });
    fireEvent.click(screen.getByLabelText("opus"));
    fireEvent.click(screen.getByLabelText("sonnet"));
    expect(screen.getByText("Choose at least one model")).toBeTruthy();
    fireEvent.click(screen.getByLabelText("haiku"));
    click("Save limits");
    expect(await screen.findByText("Limits saved")).toBeTruthy();
    expect(calls.find((c) => c.method === "PUT")?.body).toEqual({ version: 3, max_teammates: 4, models: ["haiku"] });
    await waitFor(() => expect(screen.queryByRole("button", { name: "Save limits" })).toBeNull());
  });

  it("shows both limits when somebody else changed them meanwhile", async () => {
    open(() => TEAM, {
      routes: {
        "PUT /api/projects/1/team/limits": () => ({
          status: 409,
          body: { code: "version_conflict", detail: "x", current: { ...TEAM, max_teammates: 9, version: 4 } },
        }),
      },
    });
    fireEvent.change(await screen.findByLabelText("Teammates at once"), { target: { value: "4" } });
    click("Save limits");
    const row = await screen.findByRole("row", { name: /Teammates at once/ });
    expect(row.textContent).toBe("Teammates at once49");
  });

  it("is only read by a member, and says that a disabled PM starts nothing", async () => {
    open(() => ({ ...TEAM, lead: { id: 9, name: "lead-bot", disabled: true } }), { admin: false });
    expect(await screen.findByRole("listitem", { name: "web-1" })).toBeTruthy();
    expect(screen.getByText(/It is disabled, so nothing starts/)).toBeTruthy();
    expect(screen.queryByRole("button")).toBeNull();
    expect(screen.queryByRole("form")).toBeNull();
  });

  it("says when the team could not be read", async () => {
    open(() => TEAM, { routes: { "GET /api/projects/1/team": () => ({ status: 500, body: {} }) } });
    expect(await screen.findByText("Something went wrong")).toBeTruthy();
  });
});
