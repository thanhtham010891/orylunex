import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { keys } from "../shared/api/keys";
import { renderApp } from "../shared/test/render";
import { AdminOnly } from "./AdminOnly";
import { SettingsTabs } from "./SettingsTabs";

const as = (access: "admin" | "member"): { data: [readonly unknown[], unknown][] } => ({
  data: [
    [keys.session, { person: { id: 1, name: "alice", access, version: 1 }, expires_at: "2027-01-01T00:00:00+00:00" }],
  ],
});
const tabs = () => screen.getAllByRole("link").map((a) => a.textContent);

describe("what a member sees of the settings", () => {
  it("is the org's and their own account; an admin sees the people and the agents too", () => {
    const { unmount } = renderApp(<SettingsTabs />, as("member"));
    expect(tabs()).toEqual(["General", "Account"]);
    unmount();
    renderApp(<SettingsTabs />, as("admin"));
    expect(tabs()).toEqual(["General", "Account", "People", "Agents"]);
  });

  it("is not an admin's page, even by its address", () => {
    const page = <AdminOnly>the agents</AdminOnly>;
    const { unmount } = renderApp(page, as("member"));
    expect(screen.getByText("Only an admin can do this.")).toBeTruthy();
    expect(screen.queryByText("the agents")).toBeNull();
    unmount();
    renderApp(page, as("admin"));
    expect(screen.getByText("the agents")).toBeTruthy();
  });
});
