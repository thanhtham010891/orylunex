import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { makeSchedule } from "../../features/schedules/testing";
import { fakeApi, renderApp } from "../../shared/test/render";
import { SchedulePage } from "./SchedulePage";

describe("SchedulePage", () => {
  it("shows the description of each run as markdown", async () => {
    fakeApi({
      "GET /api/schedules/4": () => ({
        body: makeSchedule({ id: 4, title: "Weekly report", description: "- sales\n- costs" }),
      }),
    });
    renderApp(<SchedulePage />, { route: "/schedules/4", path: "/schedules/:scheduleId" });
    const template = await screen.findByRole("region", { name: "Each run starts with" });
    expect(
      within(template)
        .getAllByRole("listitem")
        .map((li) => li.textContent),
    ).toEqual(["sales", "costs"]);
  });

  it("shows the schedule and pauses it", async () => {
    const calls = fakeApi({
      "GET /api/schedules/4": () => ({ body: makeSchedule({ id: 4, title: "Weekly report", run_count: 3 }) }),
      "POST /api/schedules/4/pause": () => ({ body: makeSchedule({ id: 4, title: "Weekly report", state: "paused" }) }),
    });
    renderApp(<SchedulePage />, { route: "/schedules/4", path: "/schedules/:scheduleId" });
    expect(await screen.findByRole("heading", { name: "Weekly report" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Pause" }));
    await waitFor(() =>
      expect(calls.some((c) => c.method === "POST" && c.path === "/api/schedules/4/pause")).toBe(true),
    );
    expect(await screen.findByText("Schedule paused")).toBeTruthy();
  });

  it("asks before moving the schedule to the trash", async () => {
    const calls = fakeApi({
      "GET /api/schedules/4": () => ({ body: makeSchedule({ id: 4, title: "Weekly report" }) }),
      "DELETE /api/schedules/4": () => ({ body: makeSchedule({ id: 4, title: "Weekly report" }) }),
    });
    renderApp(<SchedulePage />, { route: "/schedules/4", path: "/schedules/:scheduleId" });
    fireEvent.click(await screen.findByRole("button", { name: "Delete" }));
    expect(screen.getByRole("heading", { name: "Move schedule to trash?" })).toBeTruthy();
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel" }));
    expect(calls.some((c) => c.method === "DELETE")).toBe(false);

    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    fireEvent.click(screen.getByRole("button", { name: "Move to trash" }));
    expect((await screen.findByTestId("landed")).textContent).toBe("/schedules");
  });
});
