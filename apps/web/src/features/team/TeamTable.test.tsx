import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { keys } from "../../shared/api/keys";
import { fakeApi, renderApp } from "../../shared/test/render";
import { TeamTable } from "./TeamTable";

const member = (id: number, name: string, kind: "human" | "agent") => ({
  actor: { id, name, kind },
  working_on: [],
  in_progress: 0,
  unfinished: 0,
  done_today: 0,
  waiting_questions: 0,
  last_activity: null,
});
const show = (team: object[], access: "admin" | "member" = "admin") => {
  fakeApi({ "GET /api/team": () => team, "GET /api/team/presence": () => [] });
  renderApp(<TeamTable onSelect={() => undefined} />, {
    data: [[keys.session, { person: { id: 1, name: "alice", access, version: 1 }, expires_at: "" }]],
  });
};

describe("TeamTable", () => {
  it("says which card is yours, and who is a person or an agent", async () => {
    show([member(1, "alice", "human"), member(2, "bob", "human"), member(3, "dev-bot", "agent")]);
    expect(await screen.findByRole("heading", { name: "alice you" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "bob person" })).toBeTruthy();
    expect(screen.getByRole("heading", { name: "dev-bot agent" })).toBeTruthy();
    expect(screen.queryByText("No agent yet.")).toBeNull();
  });

  it("points an admin to where agents are added", async () => {
    show([member(1, "alice", "human"), member(2, "bob", "human")]);
    expect(await screen.findByRole("link", { name: "Settings → Agents" })).toBeTruthy();
  });

  it("offers a member no page they cannot use", async () => {
    show([member(1, "alice", "human")], "member");
    expect(await screen.findByText(/An admin adds them\./)).toBeTruthy();
    expect(screen.queryByRole("link", { name: "Settings → Agents" })).toBeNull();
  });
});
