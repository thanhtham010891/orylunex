import { afterEach, describe, expect, it } from "vitest";
import { defaultChoice, storedMachine, storeMachine, teamOf } from "./startDefaults";
import type { Agent, Role } from "./types";

const agent = (roles: [number, Role][], more: Partial<Agent> = {}): Agent => ({
  id: "act_aaaaaaaa",
  actor_id: 2,
  name: "bot",
  projects: roles.map(([project_id, role]) => ({ project_id, role, specialty: null })),
  disabled: false,
  created_at: "2026-12-01T00:00:00+00:00",
  version: 1,
  ...more,
});

describe("the defaults of Start orbit come from all the agent's roles", () => {
  it("chooses opus for a PM anywhere, sonnet otherwise", () => {
    expect(
      defaultChoice(
        agent([
          [1, "developer"],
          [2, "pm"],
        ]),
      ).model,
    ).toBe("opus");
    expect(defaultChoice(agent([[1, "developer"]])).model).toBe("sonnet");
  });

  it("lists the agents of a project that can start: not disabled, not a viewer there", () => {
    const pm = agent([[1, "pm"]], { id: "act_pppppppp" });
    const viewer = agent(
      [
        [1, "viewer"],
        [2, "developer"],
      ],
      { id: "act_vvvvvvvv" },
    );
    const off = agent([[1, "developer"]], { id: "act_dddddddd", disabled: true });
    expect(teamOf([pm, viewer, off], 1).map((a) => a.id)).toEqual(["act_pppppppp"]);
  });
});

describe("the machine's fields are kept in this browser, never a token", () => {
  afterEach(() => localStorage.clear());
  const fileOnly = { setup: "", merge_status: "Ready to merge" };

  it("gives the defaults first, then what was kept", () => {
    expect(storedMachine(1)).toEqual({
      repository: "",
      base_branch: "main",
      check_command: "",
      mcp_url: "",
      ...fileOnly,
    });
    const kept = {
      repository: "/w/shop",
      base_branch: "dev",
      check_command: "make",
      mcp_url: "http://h:1",
      setup: "npm ci --ignore-scripts",
      merge_status: "To merge",
    };
    storeMachine(1, kept);
    expect(storedMachine(1)).toEqual(kept);
    // Another project has its own repository; the MCP address is the same for all.
    expect(storedMachine(2)).toMatchObject({ repository: "", check_command: "", setup: "", mcp_url: "http://h:1" });
    storeMachine(2, { ...kept, repository: "/w/admin" });
    expect([storedMachine(1).repository, storedMachine(2).repository]).toEqual(["/w/shop", "/w/admin"]);
  });

  it("ignores what is not its own", () => {
    localStorage.setItem(
      "orylunex.start-orbit",
      JSON.stringify({ projects: { 1: { repository: 7, base_branch: "x" }, 2: null } }),
    );
    expect(storedMachine(1)).toEqual({ repository: "", base_branch: "x", check_command: "", mcp_url: "", ...fileOnly });
    localStorage.setItem("orylunex.start-orbit", "null");
    expect(storedMachine(1).base_branch).toBe("main");
    localStorage.setItem("orylunex.start-orbit", "{");
    expect(storedMachine(1).base_branch).toBe("main");
  });
});
