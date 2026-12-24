import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { LIMITS } from "../../../shared/api/limits";
import { dayNumber, fromDayNumber } from "../../../shared/lib/dates";
import { orgTodayIso } from "../../../shared/lib/orgDate";
import { fakeApi, renderApp } from "../../../shared/test/render";
import { makeTask } from "../testing";
import { BulkBar } from "./BulkBar";

const none = () => undefined;

function renderBar(count: number) {
  const tasks = Array.from({ length: count }, (_, i) => makeTask({ id: i + 1, title: `Task ${i + 1}` }));
  const calls = fakeApi({ "GET /api/projects": () => ({ body: [] }) });
  renderApp(<BulkBar tasks={tasks} home={false} onClear={none} onTrashed={none} />);
  return calls;
}

function disabled(role: "combobox" | "button", name: string) {
  const control = screen.getByRole(role, { name });
  return control instanceof HTMLSelectElement || control instanceof HTMLButtonElement ? control.disabled : undefined;
}

const ACTIONS = [
  ["combobox", "Set status"],
  ["combobox", "Set priority"],
  ["button", "Due date…"],
  ["button", "Tags…"],
  ["button", "Move to trash"],
] as const;

describe("BulkBar", () => {
  it("offers every action up to the API's limit", () => {
    renderBar(LIMITS.bulkTasks);
    expect(screen.queryByText(/tasks at once/)).toBeNull();
    for (const [role, name] of ACTIONS) expect(disabled(role, name)).toBe(false);
  });

  it("changes nothing past the limit, and says how many to unselect", () => {
    const calls = renderBar(LIMITS.bulkTasks + 2);
    expect(screen.getByText(`At most ${LIMITS.bulkTasks} tasks at once: unselect 2.`)).toBeTruthy();
    for (const [role, name] of ACTIONS) expect(disabled(role, name)).toBe(true);
    expect(calls.some((c) => c.path.startsWith("/api/tasks/bulk"))).toBe(false);
  });

  it("sets the due date of all of them with one click", async () => {
    const tasks = [makeTask({ id: 1 }), makeTask({ id: 2 })];
    const calls = fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "POST /api/tasks/bulk": () => ({ body: tasks }),
    });
    renderApp(<BulkBar tasks={tasks} home={false} onClear={none} onTrashed={none} />);
    fireEvent.click(screen.getByRole("button", { name: "Due date…" }));
    const dialog = await screen.findByRole("dialog");
    fireEvent.click(within(dialog).getByRole("button", { name: /^Due tomorrow, / }));
    const tomorrow = fromDayNumber(dayNumber(orgTodayIso()) + 1);
    expect(within(dialog).getByLabelText<HTMLInputElement>("Due date").value).toBe(tomorrow);
    fireEvent.click(within(dialog).getByRole("button", { name: "Set due date" }));
    await waitFor(() =>
      expect(calls.find((c) => c.path === "/api/tasks/bulk")?.body).toMatchObject({ changes: { due: tomorrow } }),
    );
  });

  it("offers the tags in use to add, and those of the selected tasks to remove", async () => {
    const tasks = [makeTask({ id: 1, tags: ["bug", "ui"] }), makeTask({ id: 2, tags: ["bug"] })];
    const calls = fakeApi({
      "GET /api/projects": () => ({ body: [] }),
      "GET /api/tags": () => ({
        body: [
          { name: "urgent", tasks: 4 },
          { name: "ui", tasks: 2 },
        ],
      }),
      "POST /api/tasks/bulk": () => ({ body: tasks }),
    });
    renderApp(<BulkBar tasks={tasks} home={false} onClear={none} onTrashed={none} />);
    fireEvent.click(screen.getByRole("button", { name: "Tags…" }));
    const dialog = await screen.findByRole("dialog");
    const names = (group: string) =>
      within(within(dialog).getByRole("group", { name: group }))
        .getAllByRole("button")
        .map((b) => b.getAttribute("aria-label"));

    // Before typing: only the tags to remove, the most common first.
    expect(within(dialog).queryByRole("group", { name: "Tags in use" })).toBeNull();
    expect(names("Tags of the selected tasks")).toEqual(["Add the tag bug, on 2 tasks", "Add the tag ui, on 1 task"]);
    fireEvent.click(within(dialog).getByRole("button", { name: "Add the tag bug, on 2 tasks" }));
    expect(within(dialog).getByLabelText<HTMLInputElement>("Tags to remove").value).toBe("bug, ");

    const add = within(dialog).getByLabelText<HTMLInputElement>("Tags to add");
    fireEvent.change(add, { target: { value: "u" } });
    expect(await screen.findByRole("group", { name: "Tags in use" })).toBeTruthy();
    expect(names("Tags in use")).toEqual(["Add the tag urgent, on 4 tasks", "Add the tag ui, on 2 tasks"]);
    fireEvent.click(within(dialog).getByRole("button", { name: "Add the tag urgent, on 4 tasks" }));
    expect(add.value).toBe("urgent, ");
    expect(document.activeElement).toBe(add);

    fireEvent.click(within(dialog).getByRole("button", { name: "Change tags" }));
    await waitFor(() =>
      expect(calls.find((c) => c.path === "/api/tasks/bulk")?.body).toMatchObject({
        changes: { add_tags: ["urgent"], remove_tags: ["bug"] },
      }),
    );
  });

  it.each([
    [
      "too many to add",
      Array.from({ length: 11 }, (_, i) => `t${i}`).join(", "),
      "",
      "At most 10 tags to add and 10 to remove.",
    ],
    ["a tag too long", "x".repeat(31), "", "A tag has at most 30 characters: " + "x".repeat(31) + " has 31."],
    ["a tag added and removed", "bug, ui", "Bug", "bug cannot be both added and removed."],
  ])("says what the API would refuse before sending: %s", (_, add, remove, problem) => {
    const calls = fakeApi({ "GET /api/projects": () => ({ body: [] }) });
    renderApp(<BulkBar tasks={[makeTask({ id: 1 })]} home={false} onClear={none} onTrashed={none} />);
    fireEvent.click(screen.getByRole("button", { name: "Tags…" }));
    const dialog = screen.getByRole("dialog");
    fireEvent.change(within(dialog).getByLabelText("Tags to add"), { target: { value: add } });
    fireEvent.change(within(dialog).getByLabelText("Tags to remove"), { target: { value: remove } });
    expect(within(dialog).getByText(problem)).toBeTruthy();
    const change = within(dialog).getByRole<HTMLButtonElement>("button", { name: "Change tags" });
    expect(change.disabled).toBe(true);
    fireEvent.click(change);
    expect(calls.some((c) => c.path === "/api/tasks/bulk")).toBe(false);
  });
});
