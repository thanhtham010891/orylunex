import { screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { fakeApi, renderApp } from "../../shared/test/render";
import { ScheduleActivity } from "./ScheduleActivity";

describe("ScheduleActivity", () => {
  it("says so when a schedule has no activity, as a task does", async () => {
    fakeApi({ "GET /api/schedules/4/history": () => ({ body: [], total: 0 }) });
    renderApp(<ScheduleActivity scheduleId={4} />);
    expect(await screen.findByText("No activity yet.")).toBeTruthy();
  });

  it("shows each event, and who did it through an assistant", async () => {
    const at = { schedule_id: 4, created_at: "2026-12-10T00:00:00+00:00", changes: {} };
    fakeApi({
      "GET /api/schedules/4/history": () => ({
        total: 2,
        body: [
          { ...at, id: 2, via: "assistant", type: "restored" },
          { ...at, id: 1, via: null, type: "created" },
        ],
      }),
    });
    renderApp(<ScheduleActivity scheduleId={4} />);
    expect((await screen.findByText("Restored from the trash")).closest("li")?.textContent).toContain(
      "by an assistant",
    );
    expect(screen.getByText("Created the schedule")).toBeTruthy();
  });
});
