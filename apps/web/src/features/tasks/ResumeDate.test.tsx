import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { dayNumber, fromDayNumber } from "../../shared/lib/dates";
import { orgTodayIso } from "../../shared/lib/orgDate";
import { fakeApi, renderApp } from "../../shared/test/render";
import { ResumeDate } from "./ResumeDate";
import { makeTask } from "./testing";

const inDays = (n: number) => fromDayNumber(dayNumber(orgTodayIso()) + n);
const waiting = (fields = {}) => makeTask({ status: "pending", ...fields });

describe("ResumeDate", () => {
  it("saves a day after today when the field is left", async () => {
    const calls = fakeApi({
      "PATCH /api/tasks/1": ({ body }) => ({ body: waiting({ version: 2, ...(body as object) }) }),
    });
    renderApp(<ResumeDate task={waiting()} />);
    const input = screen.getByLabelText("Resume on");
    expect(input.getAttribute("min")).toBe(inDays(1));
    fireEvent.change(input, { target: { value: inDays(3) } });
    fireEvent.blur(input);
    await waitFor(() =>
      expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ resume_on: inDays(3), version: 1 }),
    );
  });

  it("refuses today without asking the server", async () => {
    const calls = fakeApi({});
    renderApp(<ResumeDate task={waiting()} />);
    const input = screen.getByLabelText("Resume on");
    fireEvent.change(input, { target: { value: inDays(0) } });
    fireEvent.blur(input);
    expect(await screen.findByText("The resume date must be after today.")).toBeTruthy();
    expect(calls).toEqual([]);
    expect((input as HTMLInputElement).value).toBe("");
  });

  it("clears the date", async () => {
    const calls = fakeApi({ "PATCH /api/tasks/1": () => ({ body: waiting({ version: 2 }) }) });
    renderApp(<ResumeDate task={waiting({ resume_on: inDays(5) })} />);
    fireEvent.click(screen.getByRole("button", { name: "Clear" }));
    await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ resume_on: null, version: 1 }));
  });
});
