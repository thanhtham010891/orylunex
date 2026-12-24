import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { keys } from "../../shared/api/keys";
import { fakeApi, renderApp } from "../../shared/test/render";
import { AccountPage } from "./AccountPage";
import { AgentsPage } from "./AgentsPage";
import { JoinPage } from "./JoinPage";
import { PeoplePage } from "./PeoplePage";

const as = (access: "admin" | "member"): { data: [readonly unknown[], unknown][] } => ({
  data: [[keys.session, { person: { id: 1, name: "alice", access, version: 1 }, expires_at: "" }]],
});
const api = () =>
  fakeApi({
    "GET /api/actors": () => [{ id: 1, name: "alice", kind: "human", access: "admin", disabled: false, version: 1 }],
    "GET /api/people/links": () => [],
    "GET /api/projects": () => [],
    "GET /api/agents": () => [],
  });

describe("the pages of accounts", () => {
  it("show anyone their own account", () => {
    api();
    renderApp(<AccountPage />, as("member"));
    expect(document.title).toContain("Account");
    expect(screen.getByRole("heading", { name: "alice" })).toBeTruthy();
    expect(screen.getByRole("button", { name: "Change password" })).toBeTruthy();
  });

  it("show the people to an admin", async () => {
    api();
    renderApp(<PeoplePage />, as("admin"));
    expect(await screen.findByRole("button", { name: "Invite" })).toBeTruthy();
    expect(await screen.findByRole("list", { name: "People" })).toBeTruthy();
  });

  it("ask the server nothing of the people for a member, and offer them no agent to add", () => {
    const calls = api();
    const { unmount } = renderApp(<PeoplePage />, as("member"));
    expect(screen.getByText("Only an admin can do this.")).toBeTruthy();
    expect(calls).toEqual([]);
    unmount();
    renderApp(<AgentsPage />, as("member"));
    expect(screen.getByText("Only an admin can do this.")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Add agent" })).toBeNull();
    expect(calls.some((c) => c.path.startsWith("/api/agents"))).toBe(false);
  });

  it("open a link without anyone signed in", () => {
    api();
    renderApp(<JoinPage />);
    expect(document.title).toContain("Join");
  });
});
