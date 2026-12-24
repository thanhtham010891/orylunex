import { fireEvent, screen, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { makeSchedule } from "../../features/schedules/testing";
import { fakeApi, renderApp } from "../../shared/test/render";
import { NewSchedulePage } from "./ScheduleFormPage";

describe("ScheduleFormPage", () => {
  it("creates a schedule with the default rule and opens it", async () => {
    const calls = fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "POST /api/schedules/preview": () => ({ body: [] }),
      "POST /api/schedules": ({ body }) => ({ status: 201, body: makeSchedule({ id: 6, ...(body as object) }) }),
    });
    renderApp(<NewSchedulePage />, { route: "/schedules/new", path: "/schedules/new" });
    const form = screen.getByRole("form", { name: "New schedule" });
    fireEvent.change(within(form).getByLabelText(/^Title/), { target: { value: "Weekly report" } });
    fireEvent.click(within(form).getByRole("button", { name: "Create schedule" }));
    expect((await screen.findByTestId("landed")).textContent).toBe("/schedules/6");
    const sent = calls.find((c) => c.method === "POST" && c.path === "/api/schedules")?.body as {
      title: string;
      rule: { trigger: string };
    };
    expect(sent.title).toBe("Weekly report");
    expect(sent.rule.trigger).toBe("fixed");
  });
});
