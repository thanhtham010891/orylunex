import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { makeSchedule } from "../../features/schedules/testing";
import { fakeApi, renderApp } from "../../shared/test/render";
import { SchedulesPage } from "./SchedulesPage";

describe("SchedulesPage", () => {
  it("lists the schedules, each linking to its page", async () => {
    fakeApi({ "GET /api/schedules": () => ({ body: [makeSchedule({ id: 4, title: "Weekly report" })] }) });
    renderApp(<SchedulesPage />);
    const list = await screen.findByRole("list", { name: "Schedules" });
    expect(
      within(list)
        .getByRole("link", { name: /Weekly report/ })
        .getAttribute("href"),
    ).toBe("/schedules/4");
  });

  it("invites to create the first schedule", async () => {
    fakeApi({ "GET /api/schedules": () => ({ body: [] }) });
    renderApp(<SchedulesPage />);
    expect(await screen.findByText("No schedules yet")).toBeTruthy();
  });

  it("lists the schedules of Home only, with a way back to its tasks", async () => {
    const calls = fakeApi({ "GET /api/schedules": () => ({ body: [] }) });
    renderApp(<SchedulesPage />, { route: "/schedules?project=none" });
    expect(await screen.findByText("No schedules yet")).toBeTruthy();
    expect(calls.find((c) => c.path === "/api/schedules")?.search.get("project")).toBe("none");
    const crumbs = screen.getByRole("navigation", { name: "Breadcrumb" });
    expect(within(crumbs).getByRole("link", { name: "Home" }).getAttribute("href")).toBe("/");
    expect(document.title).toMatch(/^Schedules · Home/);
  });

  it("in a project, lists its schedules and starts a new one in it", async () => {
    const calls = fakeApi({ "GET /api/schedules": () => ({ body: [] }) });
    renderApp(<SchedulesPage />, { route: "/schedules?project=3" });
    expect(await screen.findByText("No schedules yet")).toBeTruthy();
    expect(calls.find((c) => c.path === "/api/schedules")?.search.get("project")).toBe("3");
    expect(screen.getByRole("link", { name: "New schedule" }).getAttribute("href")).toBe("/schedules/new?project=3");
  });
});
