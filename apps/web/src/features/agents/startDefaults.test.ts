import { afterEach, describe, expect, it } from "vitest";
import { leadOf, storedMachine, storeMachine } from "./startDefaults";
import type { Agent, Role } from "./types";

const agent = (roles: [number, Role][], more: Partial<Agent> = {}): Agent => ({
  id: "act_aaaaaaaa",
  actor_id: 2,
  name: "bot",
  projects: roles.map(([project_id, role]) => ({ project_id, role, specialty: null })),
  disabled: false,
  made_by_project: null,
  created_at: "2026-12-01T00:00:00+00:00",
  version: 1,
  ...more,
});

describe("the lead of a project is its project manager", () => {
  it("is not one of another project, nor a disabled one", () => {
    const elsewhere = agent(
      [
        [1, "teammate"],
        [2, "pm"],
      ],
      { id: "act_eeeeeeee" },
    );
    const off = agent([[1, "pm"]], { id: "act_dddddddd", disabled: true });
    const pm = agent([[1, "pm"]], { id: "act_pppppppp" });
    expect(leadOf([elsewhere, off, pm], 1)?.id).toBe("act_pppppppp");
    expect(leadOf([elsewhere, off], 1)).toBeUndefined();
  });
});

describe("the machine's fields are kept in this browser, never a token", () => {
  afterEach(() => localStorage.clear());

  it("gives the defaults first, then what was kept", () => {
    expect(storedMachine(1)).toEqual({
      repository: "",
      base_branch: "main",
      check_command: "",
      mcp_url: "",
      setup: "",
      claude_config_dir: "",
    });
    const kept = {
      repository: "/w/shop",
      base_branch: "dev",
      check_command: "make",
      mcp_url: "http://h:1",
      setup: "npm ci --ignore-scripts",
      claude_config_dir: "~/.claude-work",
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
    expect(storedMachine(1)).toEqual({
      repository: "",
      base_branch: "x",
      check_command: "",
      mcp_url: "",
      setup: "",
      claude_config_dir: "",
    });
    localStorage.setItem("orylunex.start-orbit", "null");
    expect(storedMachine(1).base_branch).toBe("main");
    localStorage.setItem("orylunex.start-orbit", "{");
    expect(storedMachine(1).base_branch).toBe("main");
  });
});
