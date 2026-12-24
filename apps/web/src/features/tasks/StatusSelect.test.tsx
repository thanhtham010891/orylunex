import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { keys } from "../../shared/api/keys";
import { fakeApi, renderApp } from "../../shared/test/render";
import { DEV_STATUSES, makeProject } from "../projects/testing";
import { StatusSelect } from "./StatusSelect";
import { makeTask } from "./testing";

const projects: [readonly unknown[], unknown] = [keys.projects, [makeProject()]];
const inDev = (fields = {}) =>
  makeTask({
    project_id: 1,
    status_id: 1,
    status_info: { id: 1, name: "To do", color: "slate", category: "open" },
    ...fields,
  });

function groups() {
  const select = screen.getByLabelText("Status");
  return [...select.querySelectorAll("optgroup")].map((g) => [
    g.label,
    [...g.querySelectorAll("option")].map((o) => o.textContent + (o.disabled ? " (off)" : "")),
  ]);
}

describe("StatusSelect", () => {
  it("lists the project's statuses grouped by category", () => {
    renderApp(<StatusSelect task={inDev()} />, { data: [projects] });
    expect(groups()).toEqual([
      ["Open", ["To do"]],
      ["In progress", ["In progress", "Review"]],
      ["Pending", ["On hold"]],
      ["Done", ["Done"]],
    ]);
    const select = screen.getByLabelText("Status");
    // The chip shows the current status; the rest of the label's text is the menu.
    expect(select.closest("label")!.textContent.replace(select.textContent, "")).toBe("To do");
  });

  it("lists the categories for a task in Home", () => {
    renderApp(<StatusSelect task={makeTask()} />, { data: [projects] });
    expect(groups().map(([g]) => g)).toEqual(["Open", "In progress", "Pending", "Done"]);
  });

  it("turns off Done while the task is blocked, and has no In progress or Pending for a milestone", () => {
    renderApp(<StatusSelect task={inDev({ blocked_by: { total: 1, open: 1 } })} />, { data: [projects] });
    expect(groups().at(-1)).toEqual(["Done", ["Done (blocked) (off)"]]);
    renderApp(<StatusSelect task={inDev({ id: 2, type: "milestone" })} />, { data: [projects] });
    const milestone = within(screen.getAllByLabelText("Status")[1]!.closest("label")!);
    expect([...milestone.getByLabelText("Status").querySelectorAll("optgroup")].map((g) => g.label)).toEqual([
      "Open",
      "Done",
    ]);
  });

  it("sends the chosen project status", async () => {
    const calls = fakeApi({
      "PATCH /api/tasks/1": ({ body }) =>
        inDev({ status: "in_progress", status_id: 5, version: 2, ...(body as object) }),
    });
    renderApp(<StatusSelect task={inDev()} />, { data: [projects] });
    fireEvent.change(screen.getByLabelText("Status"), { target: { value: `s:${DEV_STATUSES[2]!.id}` } });
    await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ status_id: 5, version: 1 }));
  });
});
