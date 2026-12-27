import { onlineManager } from "@tanstack/react-query";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fakeApi, renderApp } from "../../shared/test/render";
import { StartOrbitDialog } from "./StartOrbitDialog";
import type { Agent } from "./types";

const membership = (project_id: number, role: Agent["projects"][number]["role"]) => ({
  project_id,
  role,
  specialty: null,
});
const PM: Agent = {
  id: "act_pppppppp",
  actor_id: 2,
  name: "pm-bot",
  projects: [membership(1, "pm"), membership(2, "pm")],
  disabled: false,
  made_by_project: null,
  created_at: "2026-12-01T00:00:00+00:00",
  version: 3,
};
const DEV: Agent = {
  ...PM,
  id: "act_dddddddd",
  actor_id: 3,
  name: "dev-bot",
  projects: [membership(1, "teammate")],
  version: 5,
};
const PROJECTS = [
  { id: 1, name: "Shop", code: "SHP" },
  { id: 2, name: "Admin", code: "ADM" },
];
const ANSWER = { text: 'project = "SHP"\n', filename: "orbit.toml", other_projects: ["ADM"] };

function open(routes: Parameters<typeof fakeApi>[0] = {}) {
  const calls = fakeApi({
    "GET /api/agents": () => [DEV, PM],
    "GET /api/agents/settings": () => ({ mcp_url: "http://10.8.0.1:8765" }),
    "POST /api/projects/1/orbit-file": () => ANSWER,
    ...routes,
  });
  const onClose = vi.fn();
  renderApp(<StartOrbitDialog open onClose={onClose} projects={PROJECTS} project={1} />);
  return { calls, onClose };
}

const model = () => screen.findByLabelText<HTMLSelectElement>("Model of pm-bot, the lead");
const field = (name: string) => screen.getByLabelText<HTMLInputElement>(name);

describe("StartOrbitDialog: the file of a project's lead, written by the server", () => {
  afterEach(() => localStorage.clear());

  it("posts the project's lead once, and warns of what its token stops", async () => {
    const { calls } = open();
    await screen.findByRole("dialog", { name: "Start orbit for Shop" });
    expect((await model()).value).toBe("opus");
    expect(screen.getByText("pm-bot also works in ADM: its new token stops the orbit files there.")).toBeTruthy();
    await waitFor(() => expect(field("MCP address").value).toBe("http://10.8.0.1:8765"));
    fireEvent.change(field("Repository folder"), { target: { value: "/w/shop" } });
    fireEvent.change(field("Check command"), { target: { value: "npm test" } });
    fireEvent.change(field("Setup command"), { target: { value: "npm ci --ignore-scripts" } });
    fireEvent.change(field("Claude config folder"), { target: { value: "~/.claude-work" } });
    fireEvent.click(screen.getByRole("button", { name: "Write orbit.toml" }));
    expect(await screen.findByLabelText<HTMLTextAreaElement>("orbit.toml")).toHaveProperty("value", ANSWER.text);
    expect(screen.getByText(/^This file holds the lead's new token.*So did that of ADM\.$/)).toBeTruthy();
    const posts = calls.filter((c) => c.method === "POST");
    expect(posts).toHaveLength(1);
    expect(posts[0]?.body).toEqual({
      repository: "/w/shop",
      base_branch: "main",
      check_command: "npm test",
      mcp_url: "http://10.8.0.1:8765",
      setup: "npm ci --ignore-scripts",
      claude_config_dir: "~/.claude-work",
      lead: { id: "act_pppppppp", version: 3, model: "opus" },
    });
    expect(localStorage.getItem("orylunex.start-orbit")).toContain("/w/shop");
    // Any change drops the file shown: it would no longer be what the dialog says.
    fireEvent.change(field("Base branch"), { target: { value: "dev" } });
    expect(screen.queryByLabelText("orbit.toml")).toBeNull();
  });

  it("says that a project without a description gives its lead nothing to plan", async () => {
    const projects = (description: string) => [{ id: 1, name: "Shop", code: "SHP", description }];
    fakeApi({ "GET /api/agents": () => [PM], "GET /api/agents/settings": () => ({ mcp_url: null }) });
    const { unmount } = renderApp(<StartOrbitDialog open onClose={vi.fn()} projects={projects(" ")} project={1} />);
    await model();
    expect(screen.getByText(/^This project has no description/)).toBeTruthy();
    unmount();
    renderApp(<StartOrbitDialog open onClose={vi.fn()} projects={projects("A shop")} project={1} />);
    await model();
    expect(screen.queryByText(/^This project has no description/)).toBeNull();
  });

  it("writes nothing without the repository folder", async () => {
    const { calls } = open({ "GET /api/agents/settings": () => ({ mcp_url: null }) });
    await model();
    fireEvent.click(screen.getByRole("button", { name: "Write orbit.toml" }));
    expect(screen.getByRole("alert").textContent).toBe(
      "Fill in the repository folder and the MCP address to write orbit.toml.",
    );
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });

  it("sends the model chosen", async () => {
    const { calls } = open();
    fireEvent.change(await model(), { target: { value: "sonnet" } });
    fireEvent.change(field("Repository folder"), { target: { value: "/w/shop" } });
    fireEvent.click(screen.getByRole("button", { name: "Write orbit.toml" }));
    await screen.findByLabelText("orbit.toml");
    expect(calls.find((c) => c.method === "POST")?.body).toMatchObject({ lead: { model: "sonnet" } });
  });

  it("writes nothing for a project without a lead", async () => {
    open({ "GET /api/agents": () => [DEV] });
    expect(await screen.findByText("This project has no agent as its project manager: add one first.")).toBeTruthy();
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Write orbit.toml" }).disabled).toBe(true);
  });

  it("lets the address be emptied, and keeps only one that is not the server's", async () => {
    open();
    await model();
    await waitFor(() => expect(field("MCP address").value).toBe("http://10.8.0.1:8765"));
    fireEvent.change(field("Repository folder"), { target: { value: "/w/shop" } });
    fireEvent.click(screen.getByRole("button", { name: "Write orbit.toml" }));
    await screen.findByLabelText("orbit.toml");
    const kept = () => JSON.parse(localStorage.getItem("orylunex.start-orbit") ?? "{}") as Record<string, string>;
    expect(kept().mcp_url).toBe("");
    fireEvent.change(field("MCP address"), { target: { value: "" } });
    expect(field("MCP address").value).toBe("");
    fireEvent.change(field("MCP address"), { target: { value: "http://other:1" } });
    fireEvent.click(screen.getByRole("button", { name: "Write orbit.toml" }));
    await screen.findByLabelText("orbit.toml");
    expect(kept().mcp_url).toBe("http://other:1");
    const { projects } = JSON.parse(localStorage.getItem("orylunex.start-orbit") ?? "{}") as {
      projects: Record<string, object>;
    };
    expect(Object.keys(kept()).sort()).toEqual(["mcp_url", "projects"]);
    expect(Object.keys(projects["1"] ?? {}).sort()).toEqual([
      "base_branch",
      "check_command",
      "claude_config_dir",
      "repository",
      "setup",
    ]);
  });

  it("shows the server's refusal", async () => {
    open({
      "POST /api/projects/1/orbit-file": () => ({
        status: 422,
        body: { detail: "pm-bot is not the project manager of this project" },
      }),
    });
    await model();
    fireEvent.change(field("Repository folder"), { target: { value: "/w/shop" } });
    fireEvent.click(screen.getByRole("button", { name: "Write orbit.toml" }));
    expect((await screen.findByRole("alert")).textContent).toContain(
      "pm-bot is not the project manager of this project",
    );
  });

  it("keeps the dialog as it is until the file is there: its tokens are shown once", async () => {
    const { onClose } = open();
    const answered = globalThis.fetch;
    let answer = () => {};
    const held = new Promise<void>((done) => (answer = done));
    vi.stubGlobal("fetch", async (path: string, init: RequestInit = {}) => {
      if (init.method === "POST") await held;
      return answered(path, init);
    });
    await model();
    await waitFor(() => expect(field("MCP address").value).toBe("http://10.8.0.1:8765"));
    fireEvent.change(field("Repository folder"), { target: { value: "/w/shop" } });
    fireEvent.click(screen.getByRole("button", { name: "Write orbit.toml" }));
    const close = screen.getByRole<HTMLButtonElement>("button", { name: "Close" });
    await waitFor(() => expect(close.disabled).toBe(true));
    expect(field("Base branch").matches(":disabled")).toBe(true);
    const escape = () => fireEvent(screen.getByRole("dialog"), new Event("cancel", { cancelable: true }));
    escape();
    expect(onClose).not.toHaveBeenCalled();
    answer();
    await screen.findByLabelText("orbit.toml");
    expect(field("Base branch").matches(":disabled")).toBe(false);
    escape();
    expect(onClose).toHaveBeenCalled();
  });

  /** Sends the file's request, which waits until `answer`. */
  async function writing() {
    const answered = globalThis.fetch;
    let answer = () => {};
    const held = new Promise<void>((done) => (answer = done));
    vi.stubGlobal("fetch", async (path: string, init: RequestInit = {}) => {
      if (init.method === "POST") await held;
      return answered(path, init);
    });
    await model();
    await waitFor(() => expect(field("MCP address").value).toBe("http://10.8.0.1:8765"));
    fireEvent.change(field("Repository folder"), { target: { value: "/w/shop" } });
    fireEvent.click(screen.getByRole("button", { name: "Write orbit.toml" }));
    return answer;
  }

  it("opens again when the browser closes it at a second Escape, until the file is there", async () => {
    const { onClose } = open();
    const answer = await writing();
    const dialog = screen.getByRole<HTMLDialogElement>("dialog");
    await waitFor(() => expect(screen.getByRole("button", { name: "Close" }).matches(":disabled")).toBe(true));
    const closed = () => {
      dialog.removeAttribute("open");
      fireEvent(dialog, new Event("close"));
    };
    closed();
    expect([dialog.open, onClose.mock.calls.length]).toEqual([true, 0]);
    answer();
    await screen.findByLabelText("orbit.toml");
    closed();
    expect(onClose).toHaveBeenCalledTimes(1);
  });

  it("may be closed when no answer comes for long, and says what that means", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      const { onClose } = open();
      const answer = await writing();
      const close = screen.getByRole<HTMLButtonElement>("button", { name: "Close" });
      await waitFor(() => expect(close.disabled).toBe(true));
      await act(() => vi.advanceTimersByTimeAsync(31_000));
      expect(within(screen.getByRole("dialog")).getByRole("status").textContent).toMatch(
        /^No answer yet\. Closed now, the lead may have a new token/,
      );
      fireEvent.click(close);
      expect(onClose).toHaveBeenCalled();
      answer();
      await screen.findByLabelText("orbit.toml");
      expect(screen.queryByText(/^No answer yet/)).toBeNull();
    } finally {
      vi.useRealTimers();
    }
  });

  it("fails at once without a network, and holds nothing back for later", async () => {
    open();
    await model();
    fireEvent.change(field("Repository folder"), { target: { value: "/w/shop" } });
    onlineManager.setOnline(false);
    try {
      vi.stubGlobal("fetch", () => Promise.reject(new TypeError("Failed to fetch")));
      fireEvent.click(screen.getByRole("button", { name: "Write orbit.toml" }));
      expect(await screen.findByRole("alert")).toBeTruthy();
      expect(screen.getByRole<HTMLButtonElement>("button", { name: "Close" }).disabled).toBe(false);
    } finally {
      onlineManager.setOnline(true);
    }
  });

  it("says that the file came, moves to it, and asks before the page is left with it", async () => {
    open();
    await model();
    const status = within(screen.getByRole("dialog")).getByRole("status");
    expect(status.textContent).toBe("");
    const leaves = () => !window.dispatchEvent(new Event("beforeunload", { cancelable: true }));
    expect(leaves()).toBe(false);
    fireEvent.change(field("Repository folder"), { target: { value: "/w/shop" } });
    fireEvent.click(screen.getByRole("button", { name: "Write orbit.toml" }));
    const section = await screen.findByRole("region", { name: "The file orbit.toml" });
    expect(status.isConnected && status.textContent).toMatch(/^This file holds the lead's new token/);
    expect(document.activeElement).toBe(section);
    expect(leaves()).toBe(true);
  });

  it("writes no second file before the agents were read again, though the first was put away", async () => {
    let hold = false;
    open();
    const answered = globalThis.fetch;
    vi.stubGlobal("fetch", (path: string, init: RequestInit = {}) => {
      if (init.method === "POST") hold = true;
      return hold && path === "/api/agents" ? new Promise(() => {}) : answered(path, init);
    });
    await model();
    fireEvent.change(field("Repository folder"), { target: { value: "/w/shop" } });
    const write = screen.getByRole<HTMLButtonElement>("button", { name: "Write orbit.toml" });
    fireEvent.click(write);
    await screen.findByLabelText("orbit.toml");
    fireEvent.change(field("Base branch"), { target: { value: "dev" } });
    expect(screen.queryByLabelText("orbit.toml")).toBeNull();
    expect(write.disabled).toBe(true);
  });

  it("says when the agents or the server's address cannot be read", async () => {
    const refused = () => ({ status: 400, body: { detail: "No" } });
    open({ "GET /api/agents": refused, "GET /api/agents/settings": refused });
    expect(await screen.findByText("Something went wrong")).toBeTruthy();
    expect(screen.queryByText(/This project has no agent/)).toBeNull();
    expect(await screen.findByText(/MCP address could not be read/)).toBeTruthy();
  });

  it("says in the dialog that nothing was copied, and selects the file", async () => {
    vi.stubGlobal("navigator", { ...navigator, clipboard: undefined });
    open();
    await model();
    fireEvent.change(field("Repository folder"), { target: { value: "/w/shop" } });
    fireEvent.click(screen.getByRole("button", { name: "Write orbit.toml" }));
    const shown = await screen.findByLabelText<HTMLTextAreaElement>("orbit.toml");
    fireEvent.click(screen.getByRole("button", { name: "Copy" }));
    expect(within(screen.getByRole("dialog")).getByText(/^Not copied/)).toBeTruthy();
    expect([shown.selectionStart, shown.selectionEnd]).toEqual([0, ANSWER.text.length]);
    vi.unstubAllGlobals();
  });

  it("copies and downloads the file, and closes", async () => {
    const writeText = vi.fn(() => Promise.resolve());
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    const createObjectURL = vi.fn(() => "blob:x");
    const revokeObjectURL = vi.fn();
    vi.stubGlobal("URL", Object.assign(URL, { createObjectURL, revokeObjectURL }));
    const click = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    const { onClose } = open();
    await model();
    fireEvent.change(field("Repository folder"), { target: { value: "/w/shop" } });
    fireEvent.click(screen.getByRole("button", { name: "Write orbit.toml" }));
    await screen.findByLabelText("orbit.toml");
    fireEvent.click(screen.getByRole("button", { name: "Copy" }));
    expect(writeText).toHaveBeenCalledWith(ANSWER.text);
    expect(await within(screen.getByRole("dialog")).findByText("Copied")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Download" }));
    expect(click).toHaveBeenCalled();
    expect(revokeObjectURL).toHaveBeenCalledWith("blob:x");
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(onClose).toHaveBeenCalled();
    click.mockRestore();
    vi.unstubAllGlobals();
  });
});
