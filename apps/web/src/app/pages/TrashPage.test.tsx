import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { setOrgPrefs } from "../../shared/lib/orgDate";
import { makeSession } from "../../features/account/testing";
import { makeSchedule } from "../../features/schedules/testing";
import { makeProject } from "../../features/projects/testing";
import { makePage, makeTrashedPage } from "../../features/wiki/testing";
import { makeTask } from "../../features/tasks/testing";
import { keys } from "../../shared/api/keys";
import { fakeApi, renderApp } from "../../shared/test/render";
import { TrashPage } from "./TrashPage";

const deleted = { deleted_at: "2026-12-10T00:00:00+00:00", purge_at: "2027-01-09T00:00:00+00:00" };

describe("TrashPage", () => {
  it("says on which of the org's days each item is removed for good", async () => {
    // 00:00 UTC on Jan 9 is still Jan 8 in Los Angeles.
    setOrgPrefs({ timezone: "America/Los_Angeles", week_start: 0, working_days: [0, 1, 2, 3, 4] });
    fakeApi({
      "GET /api/trash": () => ({ body: [makeTask({ id: 7, title: "Old idea", ...deleted })], total: 1 }),
      "GET /api/trash/pages": () => ({ body: [], total: 0 }),
      "GET /api/trash/schedules": () => ({ body: [], total: 0 }),
    });
    renderApp(<TrashPage />);
    expect(await screen.findByText(/Removed permanently on Jan 8, 2027/)).toBeTruthy();
    setOrgPrefs({ timezone: "UTC", week_start: 0, working_days: [0, 1, 2, 3, 4] });
  });

  it("lists deleted tasks and schedules, and restores a task", async () => {
    const calls = fakeApi({
      "GET /api/trash": () => ({ body: [makeTask({ id: 7, title: "Old idea", ...deleted })], total: 1 }),
      "GET /api/trash/pages": () => ({ body: [], total: 0 }),
      "GET /api/trash/schedules": () => ({
        body: [makeSchedule({ id: 2, title: "Old report", ...deleted })],
        total: 1,
      }),
      "POST /api/tasks/7/restore": () => ({ body: makeTask({ id: 7, title: "Old idea" }) }),
    });
    renderApp(<TrashPage />);
    expect(await screen.findByText("Old idea")).toBeTruthy();
    expect(await screen.findByText("Old report")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: 'Restore "Old idea"' }));
    await waitFor(() => expect(calls.some((c) => c.method === "POST" && c.path === "/api/tasks/7/restore")).toBe(true));
    expect(await screen.findByText('"Old idea" restored')).toBeTruthy();
  });

  it("offers to delete for good to an admin, and only to restore to a member", async () => {
    const show = async (access: "admin" | "member") => {
      fakeApi({
        "GET /api/trash": () => ({ body: [makeTask({ id: 7, title: "Old idea", ...deleted })], total: 1 }),
        "GET /api/trash/pages": () => ({ body: [], total: 0 }),
        "GET /api/trash/schedules": () => ({
          body: [makeSchedule({ id: 2, title: "Old report", ...deleted })],
          total: 1,
        }),
      });
      const { unmount } = renderApp(<TrashPage />, { data: [[keys.session, makeSession({ access })]] });
      await screen.findByText("Old idea");
      await screen.findByText("Old report");
      const names = screen.getAllByRole("button").map((b) => b.getAttribute("aria-label") ?? b.textContent);
      unmount();
      return names;
    };
    expect(await show("admin")).toEqual([
      "Empty trash",
      'Restore "Old report"',
      'Delete "Old report" forever',
      'Restore "Old idea"',
      'Delete "Old idea" forever',
    ]);
    expect(await show("member")).toEqual(['Restore "Old report"', 'Restore "Old idea"']);
  });

  it("does not ask again about an old question once an admin made a member is an admin again", async () => {
    fakeApi({
      "GET /api/trash": () => ({ body: [makeTask({ id: 7, title: "Old idea", ...deleted })], total: 1 }),
      "GET /api/trash/pages": () => ({ body: [], total: 0 }),
      "GET /api/trash/schedules": () => ({ body: [], total: 0 }),
    });
    const { client } = renderApp(<TrashPage />, { data: [[keys.session, makeSession({ access: "admin" })]] });
    const become = (access: "admin" | "member") =>
      act(() => void client.setQueryData(keys.session, makeSession({ access })));
    fireEvent.click(await screen.findByRole("button", { name: 'Delete "Old idea" forever' }));
    expect(screen.getByRole("dialog", { name: "Delete forever?" })).toBeTruthy();
    become("member");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    become("admin");
    expect(await screen.findByRole("button", { name: 'Delete "Old idea" forever' })).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  // Emptying the trash swaps its lists for "Trash is empty": the toasts must not depend on the lists staying.
  it("confirms restoring the last item of the trash", async () => {
    let tasks = [makeTask({ id: 7, title: "Old idea", ...deleted })];
    fakeApi({
      "GET /api/trash": () => ({ body: tasks, total: tasks.length }),
      "GET /api/trash/pages": () => ({ body: [], total: 0 }),
      "GET /api/trash/schedules": () => ({ body: [], total: 0 }),
      "POST /api/tasks/7/restore": () => {
        tasks = [];
        return { body: makeTask({ id: 7, title: "Old idea" }) };
      },
    });
    renderApp(<TrashPage />);
    fireEvent.click(await screen.findByRole("button", { name: 'Restore "Old idea"' }));
    expect(await screen.findByText("Trash is empty")).toBeTruthy();
    expect(await screen.findByText('"Old idea" restored')).toBeTruthy();
  });

  it("confirms deleting the last item of the trash forever", async () => {
    let schedules = [makeSchedule({ id: 2, title: "Old report", ...deleted })];
    fakeApi({
      "GET /api/trash": () => ({ body: [], total: 0 }),
      "GET /api/trash/pages": () => ({ body: [], total: 0 }),
      "GET /api/trash/schedules": () => ({ body: schedules, total: schedules.length }),
      "DELETE /api/trash/schedules/2": () => {
        schedules = [];
        return { status: 204 };
      },
    });
    renderApp(<TrashPage />);
    fireEvent.click(await screen.findByRole("button", { name: 'Delete "Old report" forever' }));
    fireEvent.click(await screen.findByRole("button", { name: "Delete forever" }));
    expect(await screen.findByText("Trash is empty")).toBeTruthy();
    expect(await screen.findByText("Schedule deleted permanently")).toBeTruthy();
  });

  // A large trash is emptied in batches, which takes seconds.
  it("says that the trash is being emptied, and cannot be asked twice meanwhile", async () => {
    let tasks = [makeTask({ id: 7, title: "Old idea", ...deleted })];
    fakeApi({
      "GET /api/trash": () => ({ body: tasks, total: tasks.length }),
      "GET /api/trash/pages": () => ({ body: [], total: 0 }),
      "GET /api/trash/schedules": () => ({ body: [], total: 0 }),
      "DELETE /api/trash": () => {
        tasks = [];
        return { body: { deleted: 1 } };
      },
    });
    const answer = fetch;
    let finish = () => {};
    const emptied = new Promise<void>((resolve) => (finish = resolve));
    vi.stubGlobal("fetch", async (input: string, init?: RequestInit) => {
      if (init?.method === "DELETE") await emptied;
      return answer(input, init);
    });
    renderApp(<TrashPage />);
    fireEvent.click(await screen.findByRole("button", { name: "Empty trash" }));
    fireEvent.click(within(await screen.findByRole("dialog")).getByRole("button", { name: "Empty trash" }));
    expect((await screen.findByRole<HTMLButtonElement>("button", { name: "Emptying…" })).disabled).toBe(true);
    finish();
    expect(await screen.findByText("1 item deleted permanently")).toBeTruthy();
    expect(await screen.findByText("Trash is empty")).toBeTruthy();
  });

  it("loads a long trash a page at a time", async () => {
    const trashed = Array.from({ length: 60 }, (_, i) => makeTask({ id: i + 1, title: `Gone ${i + 1}`, ...deleted }));
    const calls = fakeApi({
      "GET /api/trash": ({ search }) => {
        const offset = Number(search.get("offset") ?? 0);
        return { body: trashed.slice(offset, offset + Number(search.get("limit"))), total: trashed.length };
      },
      "GET /api/trash/pages": () => ({ body: [], total: 0 }),
      "GET /api/trash/schedules": () => ({ body: [], total: 0 }),
    });
    renderApp(<TrashPage />);
    expect(await screen.findByText("Gone 50")).toBeTruthy();
    expect(screen.queryByText("Gone 51")).toBeNull();
    expect(screen.getByText("Showing 50 of 60")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Show more tasks" }));
    expect(await screen.findByText("Gone 60")).toBeTruthy();
    expect(screen.queryByRole("button", { name: /^Show more/ })).toBeNull();
    expect(calls.filter((c) => c.path === "/api/trash").map((c) => c.search.get("offset"))).toEqual([null, "50"]);
  });

  it("loads many deleted schedules a page at a time too", async () => {
    const trashed = Array.from({ length: 55 }, (_, i) =>
      makeSchedule({ id: i + 1, title: `Report ${i + 1}`, ...deleted }),
    );
    fakeApi({
      "GET /api/trash": () => ({ body: [], total: 0 }),
      "GET /api/trash/pages": () => ({ body: [], total: 0 }),
      "GET /api/trash/schedules": ({ search }) => {
        const offset = Number(search.get("offset") ?? 0);
        return { body: trashed.slice(offset, offset + Number(search.get("limit"))), total: trashed.length };
      },
    });
    renderApp(<TrashPage />);
    expect(await screen.findByText("Report 50")).toBeTruthy();
    expect(screen.queryByText("Report 51")).toBeNull();
    expect(screen.getByText("Showing 50 of 55")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Show more schedules" }));
    expect(await screen.findByText("Report 55")).toBeTruthy();
  });

  it("says when the trash is empty", async () => {
    fakeApi({
      "GET /api/trash": () => ({ body: [], total: 0 }),
      "GET /api/trash/pages": () => ({ body: [], total: 0 }),
      "GET /api/trash/schedules": () => ({ body: [], total: 0 }),
    });
    renderApp(<TrashPage />);
    expect(await screen.findByText("Trash is empty")).toBeTruthy();
  });

  it("lists deleted pages with those that went along, and asks where one goes whose project was deleted", async () => {
    const calls = fakeApi({
      "GET /api/trash": () => ({ body: [], total: 0 }),
      "GET /api/trash/schedules": () => ({ body: [], total: 0 }),
      "GET /api/projects": () => [makeProject({ id: 9, name: "Shop" }), makeProject({ id: 10, name: "Blog" })],
      "GET /api/trash/pages": () => ({
        body: [
          makeTrashedPage({ id: 1, title: "Product", pages: 2 }),
          makeTrashedPage({ id: 2, title: "Buyers", trashed_with: 1 }),
          makeTrashedPage({ id: 3, title: "Old", project_id: null }),
        ],
        total: 3,
      }),
      "POST /api/wiki/1/restore": () => makePage(),
      "POST /api/wiki/3/restore": () => makePage({ id: 3 }),
    });
    renderApp(<TrashPage />, { data: [[keys.session, makeSession({ access: "admin" })]] });
    const list = within(await screen.findByRole("list", { name: "Deleted pages" }));
    const [product, buyers] = list.getAllByRole("listitem");
    expect(product?.textContent).toMatch(/Shop.*2 pages/);
    expect(buyers?.textContent).toMatch(/With “Product”/);
    fireEvent.click(list.getByRole("button", { name: 'Delete "Product" forever' }));
    expect(screen.getByText(/^"Product" and the 1 page inside will be permanently deleted/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    fireEvent.click(list.getByRole("button", { name: 'Restore "Product"' }));
    expect(await screen.findByText('"Product" restored')).toBeTruthy();

    fireEvent.click(list.getByRole("button", { name: 'Restore "Old"' }));
    const dialog = within(screen.getByRole("dialog", { name: "Restore to which project?" }));
    fireEvent.change(dialog.getByLabelText("Project"), { target: { value: "10" } });
    fireEvent.click(dialog.getByRole("button", { name: "Restore" }));
    expect(await screen.findByText('"Old" restored')).toBeTruthy();
    expect(calls.filter((c) => c.method === "POST").map((c) => c.body)).toEqual([{}, { project_id: 10 }]);
  });

  it("cannot restore a page while there is no project", async () => {
    fakeApi({
      "GET /api/trash": () => ({ body: [], total: 0 }),
      "GET /api/trash/schedules": () => ({ body: [], total: 0 }),
      "GET /api/projects": () => [],
      "GET /api/trash/pages": () => ({ body: [makeTrashedPage({ title: "Old", project_id: null })], total: 1 }),
    });
    renderApp(<TrashPage />);
    fireEvent.click(await screen.findByRole("button", { name: 'Restore "Old"' }));
    expect(await screen.findByText(/^Create a project first/)).toBeTruthy();
  });
});
