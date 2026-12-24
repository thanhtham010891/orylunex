import { fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { fakeApi, renderApp } from "../../shared/test/render";
import { ScheduleForm } from "./ScheduleForm";
import { makeSchedule } from "./testing";

const mine = makeSchedule({ id: 4, title: "Mine", version: 2 });

describe("ScheduleForm", () => {
  it("never cuts a long description: the browser would, without a word", () => {
    fakeApi({ "GET /api/projects": () => ({ body: [] }), "POST /api/schedules/preview": () => ({ body: [] }) });
    renderApp(<ScheduleForm schedule={mine} presetProject={null} />);
    expect(screen.getByLabelText("Description").hasAttribute("maxlength")).toBe(false);
  });

  it("previews the next runs of a saved schedule after the runs it has", async () => {
    const calls = fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "POST /api/schedules/preview": () => ({ body: [] }),
    });
    renderApp(<ScheduleForm schedule={mine} presetProject={null} />);
    expect(await screen.findByText("This rule has no more runs.")).toBeTruthy();
    expect(calls.find((c) => c.path === "/api/schedules/preview")?.body).toEqual(
      expect.objectContaining({ schedule_id: 4 }),
    );
  });

  it("saves with the version it was loaded at, then goes to the schedule", async () => {
    const calls = fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "POST /api/schedules/preview": () => ({ body: [] }),
      "PATCH /api/schedules/4": ({ body }) => ({ body: makeSchedule({ id: 4, ...(body as object), version: 3 }) }),
    });
    renderApp(<ScheduleForm schedule={mine} presetProject={null} />, {
      route: "/schedules/4/edit",
      path: "/schedules/:scheduleId/edit",
    });
    const form = screen.getByRole("form", { name: "Edit schedule" });
    fireEvent.change(within(form).getByLabelText(/^Title/), { target: { value: "Renamed" } });
    fireEvent.click(within(form).getByRole("button", { name: "Save changes" }));
    expect((await screen.findByTestId("landed")).textContent).toBe("/schedules/4");
    expect(calls.filter((c) => c.method === "PATCH").map((c) => c.body)).toEqual([
      expect.objectContaining({ title: "Renamed", version: 2 }),
    ]);
  });

  it("after a conflict, keeps my changes and saves them against the latest version", async () => {
    let saves = 0;
    const calls = fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "POST /api/schedules/preview": () => ({ body: [] }),
      "PATCH /api/schedules/4": ({ body }) =>
        ++saves === 1
          ? {
              status: 409,
              body: { code: "version_conflict", current: makeSchedule({ id: 4, title: "Theirs", version: 3 }) },
            }
          : { body: makeSchedule({ id: 4, ...(body as object), version: 4 }) },
    });
    renderApp(<ScheduleForm schedule={mine} presetProject={null} />, {
      route: "/schedules/4/edit",
      path: "/schedules/:scheduleId/edit",
    });
    const form = screen.getByRole("form", { name: "Edit schedule" });
    fireEvent.change(within(form).getByLabelText(/^Title/), { target: { value: "My title" } });
    fireEvent.click(within(form).getByRole("button", { name: "Save changes" }));
    const dialog = await screen.findByTestId("conflict-dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: "Keep my changes" }));
    expect((await screen.findByTestId("landed")).textContent).toBe("/schedules/4");
    expect(calls.filter((c) => c.method === "PATCH").map((c) => c.body)).toEqual([
      expect.objectContaining({ title: "My title", version: 2 }),
      expect.objectContaining({ title: "My title", version: 3 }),
    ]);
  });

  it("shows a validation error at its field without asking the server", async () => {
    const calls = fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "POST /api/schedules/preview": () => ({ body: [] }),
    });
    renderApp(<ScheduleForm schedule={null} presetProject={null} />);
    fireEvent.click(screen.getByRole("button", { name: "Create schedule" }));
    expect(await screen.findByText("Title is required.")).toBeTruthy();
    expect(calls.some((c) => c.method === "POST" && c.path === "/api/schedules")).toBe(false);
  });
});
