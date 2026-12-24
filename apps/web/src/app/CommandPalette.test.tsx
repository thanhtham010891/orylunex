import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { makeProject } from "../features/projects/testing";
import { makeTask } from "../features/tasks/testing";
import { fakeApi, renderApp, type Routes } from "../shared/test/render";
import { CommandPalette } from "./CommandPalette";

function open() {
  const calls = fakeApi({
    "GET /api/projects": () => ({
      body: [makeProject({ id: 5, name: "Kế hoạch quý" }), makeProject({ id: 6, name: "Web" })],
    }),
    "GET /api/tasks": ({ search }) => ({
      body: search.get("q")
        ? [makeTask({ id: 9, title: "Write the plan" })]
        : [makeTask({ id: 1, title: "Call the bank" }), makeTask({ id: 2, title: "Pay rent", status: "done" })],
      total: 2,
    }),
  });
  const onClose = vi.fn();
  renderApp(<CommandPalette onClose={onClose} />, { route: "/", path: "/" });
  return { calls, onClose };
}

const box = () => screen.getByRole("combobox", { name: "Find a task, a project or a page" });
const options = (group: string) =>
  within(screen.getByRole("group", { name: group }))
    .getAllByRole("option")
    .map((o) => o.textContent);

describe("CommandPalette", () => {
  it("starts with the tasks changed last, the projects and the pages", async () => {
    const { calls } = open();
    expect(await screen.findByRole("group", { name: "Recently changed tasks" })).toBeTruthy();
    expect(options("Recently changed tasks")).toEqual(["Call the bankHome", "Pay rentHome"]);
    const asked = calls.find((c) => c.path === "/api/tasks")?.search;
    expect([asked?.get("sort"), asked?.get("order"), asked?.get("q")]).toEqual(["updated_at", "desc", null]);
    expect(options("Projects")).toEqual(["Kế hoạch quý", "Web"]);
    expect(options("Go to")).toContain("Settings");
  });

  it("asks the server for tasks, and matches projects and pages here, accents as typed", async () => {
    const { calls } = open();
    fireEvent.change(box(), { target: { value: "kế" } });
    expect(await screen.findByRole("group", { name: "Tasks" })).toBeTruthy();
    expect(calls.some((c) => c.search.get("q") === "kế")).toBe(true);
    expect(options("Projects")).toEqual(["Kế hoạch quý"]);
    expect(screen.queryByRole("group", { name: "Go to" })).toBeNull();
  });

  it("moves with the arrows and opens with Enter", async () => {
    open();
    fireEvent.change(box(), { target: { value: "web" } });
    await waitFor(() => expect(options("Projects")).toEqual(["Web"]));
    // The server's answer replaces the tasks changed last.
    await waitFor(() => expect(options("Tasks")).toEqual(["Write the planHome"]));
    // The project was found first: the task that came above it does not take its place.
    expect(screen.getByRole("option", { selected: true }).textContent).toBe("Web");
    fireEvent.keyDown(box(), { key: "ArrowUp" });
    expect(screen.getByRole("option", { selected: true }).textContent).toBe("Write the planHome");
    fireEvent.keyDown(box(), { key: "ArrowDown" });
    fireEvent.keyDown(box(), { key: "Enter" });
    expect(screen.getByTestId("landed").textContent).toBe("/projects/6");
  });

  it("chooses the task changed last when it opens, and nothing before it is known", async () => {
    open();
    fireEvent.keyDown(box(), { key: "Enter" });
    expect(screen.queryByTestId("landed")).toBeNull();
    await waitFor(() => expect(screen.getByRole("option", { selected: true }).textContent).toBe("Call the bankHome"));
  });

  describe("given a number", () => {
    const task77 = makeTask({ id: 77, title: "Fix the login" });
    function find(text: string, routes: Routes = {}) {
      const calls = fakeApi({
        "GET /api/projects": () => [makeProject({ id: 5, name: "Route 77" })],
        "GET /api/tasks": ({ search }) => ({
          body: search.get("q") ? [makeTask({ id: 3, title: "Buy 77 chairs" }), task77] : [],
          total: 2,
        }),
        // In a body: a task has a status, which a bare answer would be read by.
        "GET /api/tasks/77": () => ({ body: task77 }),
        ...routes,
      });
      renderApp(<CommandPalette onClose={() => undefined} />, { route: "/", path: "/" });
      fireEvent.change(box(), { target: { value: text } });
      return calls;
    }
    const chosen = () => screen.queryByRole("option", { selected: true })?.textContent;

    it("offers that task first, once, then those with the number in their text", async () => {
      find("77");
      await waitFor(() => expect(options("Tasks")).toEqual(["#77 Fix the loginHome", "Buy 77 chairsHome"]));
      // Not the project, which is found at once: the task was still looked for.
      expect(chosen()).toBe("#77 Fix the loginHome");
      fireEvent.keyDown(box(), { key: "Enter" });
      expect(screen.getByTestId("landed").textContent).toBe("/tasks/77");
    });

    it("written #77, offers that task only", async () => {
      const calls = find("#77");
      await waitFor(() => expect(options("Tasks")).toEqual(["#77 Fix the loginHome"]));
      expect(calls.some((c) => c.search.get("q"))).toBe(false);
    });

    it("of no task, adds no line", async () => {
      find("#78");
      expect(await screen.findByText('Nothing matches "#78".')).toBeTruthy();
      expect(screen.queryAllByRole("option")).toEqual([]);
    });
  });

  it("opens the views and the forms of the project shown, and names it", async () => {
    fakeApi({
      "GET /api/projects": () => [makeProject({ id: 6, name: "Web" })],
      "GET /api/tasks": () => ({ body: [], total: 0 }),
    });
    renderApp(<CommandPalette onClose={() => undefined} />, { route: "/activity?project=6", path: "/activity" });
    await waitFor(() => expect(options("Go to")).toContain("ActivityWeb"));
    expect(options("Go to")).toEqual([
      ...["Waiting for you", "Schedules", "Milestones", "Activity"].map((view) => `${view}Web`),
      ...["New task", "New milestone", "New schedule"].map((form) => `${form}Web`),
      ...["Home", "All tasks", "Trash", "Settings", "New project"],
    ]);
    fireEvent.click(screen.getByRole("option", { name: /^Milestones/ }));
    expect(screen.getByTestId("landed").textContent).toBe("/milestones");
  });

  it("says when nothing matches", async () => {
    fakeApi({ "GET /api/projects": () => ({ body: [] }), "GET /api/tasks": () => ({ body: [], total: 0 }) });
    renderApp(<CommandPalette onClose={() => undefined} />);
    fireEvent.change(box(), { target: { value: "zzz" } });
    expect(await screen.findByText('Nothing matches "zzz".')).toBeTruthy();
  });
});
