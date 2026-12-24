import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { makeTask } from "../../features/tasks/testing";
import { fakeApi, renderApp } from "../../shared/test/render";
import { EditTaskPage, NewTaskPage } from "./TaskFormPage";

describe("TaskFormPage", () => {
  it("creates a task and opens it", async () => {
    const calls = fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "POST /api/tasks": ({ body }) => ({ status: 201, body: makeTask({ id: 12, ...(body as object) }) }),
    });
    renderApp(<NewTaskPage />, { route: "/tasks/new", path: "/tasks/new" });
    const form = screen.getByRole("form", { name: "New task" });
    fireEvent.change(within(form).getByLabelText(/^Title/), { target: { value: "Write the report" } });
    fireEvent.click(within(form).getByRole("button", { name: "Create task" }));
    expect((await screen.findByTestId("landed")).textContent).toBe("/tasks/12");
    expect(calls.find((c) => c.method === "POST")?.body).toMatchObject({ title: "Write the report", type: "normal" });
  });

  it("says no filler, and counts the characters of a field only near its limit", () => {
    fakeApi({ "GET /api/projects": () => ({ body: [] }) });
    renderApp(<NewTaskPage />, { route: "/tasks/new", path: "/tasks/new" });
    const form = screen.getByRole("form", { name: "New task" });
    expect(screen.queryByText("Fill in the details below.")).toBeNull();
    expect(screen.queryByText("0/100")).toBeNull();
    fireEvent.change(within(form).getByLabelText(/^Title/), { target: { value: "x".repeat(79) } });
    expect(screen.queryByText("79/100")).toBeNull();
    fireEvent.change(within(form).getByLabelText(/^Title/), { target: { value: "x".repeat(80) } });
    expect(screen.getByText("80/100")).toBeTruthy();
  });

  it("refuses an empty title without asking the server", async () => {
    const calls = fakeApi({ "GET /api/projects": () => ({ body: [] }) });
    renderApp(<NewTaskPage />, { route: "/tasks/new", path: "/tasks/new" });
    fireEvent.click(screen.getByRole("button", { name: "Create task" }));
    await waitFor(() => expect(screen.getByLabelText(/^Title/).getAttribute("aria-invalid")).toBe("true"));
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });

  it("says at once why the project of a task in one is locked: the select takes no focus to show it on", async () => {
    fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "GET /api/tasks/3": () => ({ body: makeTask({ id: 3, title: "Old title", project_id: 2 }) }),
    });
    renderApp(<EditTaskPage />, { route: "/tasks/3/edit", path: "/tasks/:taskId/edit" });
    expect(await screen.findByText("A task stays in its project.")).toBeTruthy();
  });

  it("saves an edit with the task's version", async () => {
    const calls = fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "GET /api/tasks/3": () => ({ body: makeTask({ id: 3, title: "Old title", version: 5 }) }),
      "PATCH /api/tasks/3": ({ body }) => ({ body: makeTask({ id: 3, ...(body as object), version: 6 }) }),
    });
    renderApp(<EditTaskPage />, { route: "/tasks/3/edit", path: "/tasks/:taskId/edit" });
    const form = await screen.findByRole("form", { name: "Edit task" });
    fireEvent.change(within(form).getByLabelText(/^Title/), { target: { value: "New title" } });
    fireEvent.click(within(form).getByRole("button", { name: "Save changes" }));
    await waitFor(() =>
      expect(calls.find((c) => c.method === "PATCH")?.body).toMatchObject({ title: "New title", version: 5 }),
    );
  });

  it("ignores a file dropped beside the box that takes it", async () => {
    fakeApi({ "GET /api/projects": () => [], "GET /api/tasks/3": () => ({ body: makeTask({ id: 3 }) }) });
    renderApp(<EditTaskPage />, { route: "/tasks/3/edit", path: "/tasks/:taskId/edit" });
    const title = await screen.findByLabelText(/^Title/);
    // Not prevented, the browser would open the file in place of the form.
    expect(fireEvent.drop(title, { dataTransfer: { files: [], types: ["Files"] } })).toBe(false);
    expect(fireEvent.drop(title, { dataTransfer: { files: [], types: ["text/plain"] } })).toBe(true);
  });
});
