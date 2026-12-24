import { fireEvent, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { CONFLICT_TEXT } from "../../../shared/api/errors";
import { fakeApi, renderApp } from "../../../shared/test/render";
import { makeTask } from "../testing";
import type { Task } from "../types";
import { TaskProperties } from "./TaskProperties";

/** Renders the panel of `task` over an API that accepts any change; returns the bodies of the changes sent. */
function open(task: Task, patch: () => unknown = () => ({ body: { ...task, version: 5 } })) {
  const calls = fakeApi({ "GET /api/projects": () => ({ body: [] }), [`PATCH /api/tasks/${task.id}`]: patch });
  const view = renderApp(<TaskProperties task={task} />);
  return { ...view, sent: () => calls.filter((c) => c.method === "PATCH").map((c) => c.body) };
}
const set = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const click = (name: string | RegExp) => fireEvent.click(screen.getByRole("button", { name }));

describe("TaskProperties", () => {
  it("changes the priority in place", async () => {
    const { sent } = open(makeTask({ version: 4 }));
    set("Priority", "high");
    expect(await screen.findByText("Priority: High")).toBeTruthy();
    expect(sent()).toEqual([{ priority: "high", version: 4 }]);
  });

  it("changes a date and its time, and gives the focus back", async () => {
    const { sent } = open(makeTask({ version: 4 }));
    click("None. Set due date");
    expect(document.activeElement).toBe(screen.getByLabelText("Due date"));
    set("Due date", "2027-03-01");
    set("Due date time (optional)", "09:30");
    click("Save");
    expect(await screen.findByText("Due date saved")).toBeTruthy();
    expect(sent()).toEqual([{ due: "2027-03-01", due_time: "09:30", version: 4 }]);
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "None. Set due date" }));
  });

  it("clears a date with its time", async () => {
    const { sent } = open(makeTask({ start_date: "2027-03-01", start_time: "09:30" }));
    click(/^Change start date/);
    click("Clear");
    await waitFor(() => expect(sent()).toEqual([{ start_date: null, start_time: null, version: 1 }]));
  });

  it("refuses a start after the due date without asking the server", () => {
    const { sent } = open(makeTask({ due: "2027-03-01" }));
    click("None. Set start date");
    set("Start date", "2027-03-02");
    click("Save");
    expect(screen.getByRole("alert").textContent).toBe("Start date must be on or before the due date.");
    fireEvent.keyDown(screen.getByLabelText("Start date"), { key: "Escape" });
    expect(screen.queryByRole("form")).toBeNull();
    expect(sent()).toEqual([]);
  });

  it("saves on the version shown when the edit began, so a change made meanwhile is a conflict", async () => {
    const before = makeTask({ version: 4, due: "2027-03-01" });
    const after = { ...before, version: 5, due: "2027-04-01" };
    const calls = fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "PATCH /api/tasks/1": () => ({
        status: 409,
        body: { detail: "The task has changed", code: "version_conflict", current: after },
      }),
    });
    function Page() {
      const [task, setTask] = useState(before);
      return (
        <>
          <button onClick={() => setTask(after)}>Refetch</button>
          <TaskProperties task={task} />
        </>
      );
    }
    renderApp(<Page />);
    click(/^Change due date/);
    click("Refetch");
    set("Due date", "2027-03-05");
    click("Save");
    expect(await screen.findByText(CONFLICT_TEXT)).toBeTruthy();
    expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ due: "2027-03-05", due_time: null, version: 4 });
    // The latest date is shown again.
    expect(await screen.findByRole("button", { name: /^Change due date: .*Apr 1, 2027/ })).toBeTruthy();
  });

  it("keeps the dates of a run with its schedule, and the date of a milestone set", () => {
    const run = open(makeTask({ type: "schedule", due: "2027-03-01", schedule: { id: 2, run_no: 3 } }));
    expect(screen.queryByRole("button", { name: /date/ })).toBeNull();
    expect(screen.getByLabelText("Priority")).toBeTruthy();
    run.unmount();
    open(makeTask({ type: "milestone", due: "2027-03-01" }));
    click(/^Change date/);
    expect(screen.queryByRole("button", { name: "Clear" })).toBeNull();
  });
});

describe("TaskProperties assignee", () => {
  it("assigns the task to an agent, and to nobody", async () => {
    const task = makeTask({ version: 4, assignee_id: 1, assignee: { id: 1, name: "Me", kind: "human" } });
    const calls = fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "GET /api/actors": () => ({
        body: [
          { id: 1, name: "Me", kind: "human" },
          { id: 2, name: "dev-bot", kind: "agent" },
        ],
      }),
      "PATCH /api/tasks/1": () => ({ body: { ...task, version: 5 } }),
    });
    renderApp(<TaskProperties task={task} />);
    expect(await screen.findByRole("option", { name: "dev-bot" })).toBeTruthy();
    set("Assignee", "2");
    expect(await screen.findByText("Assigned to dev-bot")).toBeTruthy();
    set("Assignee", "");
    expect(await screen.findByText("Assigned to nobody")).toBeTruthy();
    expect(calls.filter((c) => c.method === "PATCH").map((c) => c.body)).toEqual([
      { assignee_id: 2, version: 4 },
      { assignee_id: null, version: 4 },
    ]);
  });

  it("shows the assignee while the people load", () => {
    fakeApi({ "GET /api/projects": () => ({ body: [] }) });
    renderApp(<TaskProperties task={makeTask({ assignee_id: 3, assignee: { id: 3, name: "qa", kind: "agent" } })} />);
    expect(screen.getByLabelText<HTMLSelectElement>("Assignee").value).toBe("3");
  });
});
