import { screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { setOrgPrefs } from "../../shared/lib/orgDate";
import { makeTask } from "../../features/tasks/testing";
import { fakeApi, renderApp } from "../../shared/test/render";
import { MilestonesPage } from "./MilestonesPage";

const milestone = (fields: Parameters<typeof makeTask>[0]) => makeTask({ type: "milestone", ...fields });

describe("MilestonesPage", () => {
  it("says on which of the org's days a milestone was reached", async () => {
    // 03:00 UTC on Dec 2 is still Dec 1 in Los Angeles, not in the zone of a browser east of it.
    setOrgPrefs({ timezone: "America/Los_Angeles", week_start: 0, working_days: [0, 1, 2, 3, 4] });
    fakeApi({
      "GET /api/tasks": ({ search }) =>
        search.get("status") === "open"
          ? { body: [], total: 0 }
          : {
              body: [milestone({ id: 6, title: "Alpha", status: "done", completed_at: "2025-12-02T03:00:00Z" })],
              total: 1,
            },
    });
    renderApp(<MilestonesPage />, { route: "/milestones?project=3" });
    const reached = await screen.findByRole("list", { name: "Reached" });
    expect(within(reached).getByText("Reached Dec 1, 2025")).toBeTruthy();
    setOrgPrefs({ timezone: "UTC", week_start: 0, working_days: [0, 1, 2, 3, 4] });
  });

  it("says which milestone ahead is ready to finish: all of its tasks are done", async () => {
    const ahead = [
      milestone({ id: 4, title: "Beta", due: "2027-03-01", blocked_by: { open: 0, total: 4 } }),
      milestone({ id: 5, title: "Launch", due: "2027-03-02" }),
    ];
    fakeApi({
      "GET /api/tasks": ({ search }) =>
        search.get("status") === "open" ? { body: ahead, total: 2 } : { body: [], total: 0 },
    });
    renderApp(<MilestonesPage />, { route: "/milestones?project=3" });
    const [beta, launch] = within(await screen.findByRole("list", { name: "Upcoming" })).getAllByRole("listitem");
    expect(beta?.textContent).toContain("Ready to finish");
    expect(beta?.textContent).toContain("Mar 1");
    expect(launch?.textContent).not.toContain("Ready to finish");
  });

  it("lists the milestones ahead, nearest first, and those reached, each with its progress", async () => {
    const calls = fakeApi({
      "GET /api/tasks": ({ search }) =>
        search.get("status") === "open"
          ? {
              body: [
                milestone({
                  id: 4,
                  title: "Beta",
                  due: "2026-01-02",
                  overdue: true,
                  blocked_by: { open: 1, total: 4 },
                }),
                milestone({ id: 5, title: "Launch", due: "2027-03-01" }),
              ],
              total: 2,
            }
          : {
              body: [milestone({ id: 6, title: "Alpha", status: "done", completed_at: "2025-12-01T10:00:00Z" })],
              total: 1,
            },
    });
    renderApp(<MilestonesPage />, { route: "/milestones?project=3" });

    const ahead = await screen.findByRole("list", { name: "Upcoming" });
    const [beta, launch] = within(ahead).getAllByRole("listitem");
    expect(
      within(beta as HTMLElement)
        .getByRole("link", { name: "Beta" })
        .getAttribute("href"),
    ).toBe("/tasks/4");
    expect(beta?.textContent).toContain("Overdue");
    expect(within(beta as HTMLElement).getByLabelText("3 of 4 tasks done")).toBeTruthy();
    expect(launch?.textContent).toContain("No tasks linked");
    expect(launch?.textContent).not.toContain("Overdue");

    const reached = await screen.findByRole("list", { name: "Reached" });
    expect(within(reached).getByText(/^Reached /)).toBeTruthy();

    const asked = calls.filter((c) => c.path === "/api/tasks").map((c) => Object.fromEntries(c.search));
    expect(asked).toContainEqual(
      expect.objectContaining({ type: "milestone", project: "3", status: "open", sort: "due", order: "asc" }),
    );
    expect(asked).toContainEqual(
      expect.objectContaining({ type: "milestone", project: "3", status: "done", sort: "completed_at", order: "desc" }),
    );
    expect(screen.getByRole("link", { name: "New milestone" }).getAttribute("href")).toBe(
      "/tasks/new?type=milestone&project=3",
    );
  });

  it("says when there is none, in Home", async () => {
    fakeApi({ "GET /api/tasks": () => ({ body: [], total: 0 }) });
    renderApp(<MilestonesPage />, { route: "/milestones" });
    expect(await screen.findByText(/No milestone ahead/)).toBeTruthy();
    expect(screen.getByText("No milestone reached yet.")).toBeTruthy();
    expect(screen.getByRole("link", { name: "New milestone" }).getAttribute("href")).toBe("/tasks/new?type=milestone");
    expect(document.title).toMatch(/^Milestones · Home/);
  });
});
