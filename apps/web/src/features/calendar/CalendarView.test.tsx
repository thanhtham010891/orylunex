import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { fakeApi, renderApp } from "../../shared/test/render";
import { makeTask } from "../tasks/testing";
import { CalendarView, NARROW } from "./CalendarView";
import { FIRST_TASKS } from "./CalendarDayCell";

const route = "/?view=calendar&month=2027-03";

function dataTransfer() {
  const data = new Map<string, string>();
  return {
    setData: (type: string, value: string) => data.set(type, value),
    getData: (type: string) => data.get(type) ?? "",
    get types() {
      return [...data.keys()];
    },
    effectAllowed: "",
    dropEffect: "",
  };
}

function open(tasks = [makeTask({ id: 1, title: "Launch", start_date: "2027-03-01", due: "2027-03-03" })]) {
  const calls = fakeApi({
    "GET /api/tasks": () => ({ body: tasks, total: tasks.length }),
    "PATCH /api/tasks/1": (call) => ({ body: { ...tasks[0], ...(call.body as object) } }),
  });
  const onDueMoved = vi.fn();
  renderApp(
    <CalendarView
      project={7}
      holidays={[{ date: "2027-03-08", name: "Women's Day", yearly: false }]}
      onDueMoved={onDueMoved}
    />,
    { route },
  );
  return { calls, onDueMoved };
}

const day = (name: RegExp) => screen.getByRole("cell", { name });

describe("CalendarView", () => {
  it("asks for the tasks due in the weeks shown, and puts each on its due day", async () => {
    const { calls } = open();
    expect(await screen.findByRole("link", { name: /Launch/ })).toBeTruthy();
    const asked = calls[0]?.search;
    expect([asked?.get("project"), asked?.get("due_from"), asked?.get("due_to")]).toEqual([
      "7",
      "2027-03-01",
      "2027-04-04",
    ]);
    expect(within(day(/Mar 3, 2027, 1 due/)).getByRole("link", { name: /Launch/ })).toBeTruthy();
    expect(day(/Mar 8, 2027, Women's Day/)).toBeTruthy();
    expect(screen.getByRole("heading", { name: /March 2027/ })).toBeTruthy();
  });

  it("moves a task dragged to another day, its start date with it", async () => {
    const { calls, onDueMoved } = open();
    const link = await screen.findByRole("link", { name: /Launch/ });
    const transfer = dataTransfer();
    fireEvent.dragStart(link, { dataTransfer: transfer });
    const target = day(/Mar 10, 2027/);
    fireEvent.dragOver(target, { dataTransfer: transfer });
    fireEvent.drop(target, { dataTransfer: transfer });

    await waitFor(() => expect(calls.some((c) => c.method === "PATCH")).toBe(true));
    expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({
      due: "2027-03-10",
      start_date: "2027-03-08",
      version: 1,
    });
    await waitFor(() =>
      expect(onDueMoved).toHaveBeenCalledWith(expect.objectContaining({ id: 1 }), {
        from: "2027-03-03",
        to: "2027-03-10",
      }),
    );
  });

  it("moves a task a week later with Alt and the down arrow", async () => {
    const { calls } = open();
    fireEvent.keyDown(await screen.findByRole("link", { name: /Launch/ }), { key: "ArrowDown", altKey: true });
    await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toMatchObject({ due: "2027-03-10" }));
    expect(await screen.findByText("Due Mar 10, 2027")).toBeTruthy();
  });

  it("never offers to move a run: its dates belong to its schedule", async () => {
    const run = makeTask({ id: 1, title: "Backup", type: "schedule", due: "2027-03-03" });
    const { calls } = open([run]);
    const link = await screen.findByRole("link", { name: /Backup/ });
    expect(link.getAttribute("draggable")).toBe("false");
    expect(link.hasAttribute("aria-keyshortcuts")).toBe(false);
    const transfer = dataTransfer();
    fireEvent.dragStart(link, { dataTransfer: transfer });
    fireEvent.drop(day(/Mar 10, 2027/), { dataTransfer: transfer });
    fireEvent.keyDown(link, { key: "ArrowDown", altKey: true });
    await new Promise((resolve) => setTimeout(resolve, 0));
    expect(calls.some((c) => c.method === "PATCH")).toBe(false);
  });

  it("ignores arrows without Alt", async () => {
    const { calls } = open();
    fireEvent.keyDown(await screen.findByRole("link", { name: /Launch/ }), { key: "ArrowDown" });
    expect(calls.some((c) => c.method === "PATCH")).toBe(false);
  });

  it("shows a few tasks a day, and all on request", async () => {
    const many = Array.from({ length: FIRST_TASKS + 2 }, (_, i) =>
      makeTask({ id: i + 1, title: `Task ${i + 1}`, due: "2027-03-15" }),
    );
    open(many);
    await screen.findByRole("link", { name: /Task 1/ });
    const cell = day(/Mar 15, 2027/);
    expect(within(cell).getAllByRole("link")).toHaveLength(FIRST_TASKS);
    fireEvent.click(within(cell).getByRole("button", { name: "+2 more" }));
    expect(within(cell).getAllByRole("link")).toHaveLength(FIRST_TASKS + 2);
  });

  it("goes to the next month", async () => {
    const { calls } = open();
    await screen.findByRole("link", { name: /Launch/ });
    fireEvent.click(screen.getByRole("button", { name: "Next month" }));
    expect(await screen.findByRole("heading", { name: /April 2027/ })).toBeTruthy();
    await waitFor(() => expect(calls.at(-1)?.search.get("due_from")).toBe("2027-03-29"));
  });
});

describe("CalendarView on a narrow screen", () => {
  const narrow = () =>
    vi.stubGlobal("matchMedia", (media: string) =>
      Object.assign(new EventTarget(), { matches: media === NARROW, media }),
    );

  it("lists the days of the month that have tasks or a holiday, each with all its tasks", async () => {
    narrow();
    const many = [
      ...Array.from({ length: FIRST_TASKS + 1 }, (_, i) =>
        makeTask({ id: i + 1, title: `Task ${i + 1}`, due: "2027-03-15" }),
      ),
      makeTask({ id: 9, title: "Before", due: "2027-02-28" }),
    ];
    open(many);
    await screen.findByRole("link", { name: /Task 1/ });
    expect(screen.queryByRole("table")).toBeNull();
    const list = screen.getByRole("list", { name: /March 2027/ });
    const days = within(list)
      .getAllByRole("listitem")
      .filter((li) => li.parentElement === list);
    expect(days.map((li) => li.getAttribute("aria-label"))).toEqual([
      expect.stringMatching(/Mar 8.*Women's Day/),
      expect.stringMatching(/Mar 15/),
    ]);
    expect(within(days[1] as HTMLElement).getAllByRole("link")).toHaveLength(FIRST_TASKS + 1);
    expect(within(days[0] as HTMLElement).getByText("Nothing due.")).toBeTruthy();
    expect(screen.queryByRole("link", { name: /Before/ })).toBeNull();
  });

  it("moves a task with Alt and an arrow, and does not drag", async () => {
    narrow();
    const { calls } = open();
    const link = await screen.findByRole("link", { name: /Launch/ });
    expect(link.getAttribute("draggable")).toBe("false");
    fireEvent.keyDown(link, { key: "ArrowRight", altKey: true });
    await waitFor(() => expect(calls.find((c) => c.method === "PATCH")?.body).toMatchObject({ due: "2027-03-04" }));
  });

  it("loads the pages of a busy month up to the most it shows, the total coming with the first one", async () => {
    const all = Array.from({ length: 1050 }, (_, i) =>
      makeTask({ id: i + 1, title: `Task ${i + 1}`, due: "2027-03-15" }),
    );
    const calls = fakeApi({
      "GET /api/tasks": ({ search }) => {
        const from = Number(search.get("offset") ?? 0);
        const body = all.slice(from, from + Number(search.get("limit")));
        return { body, total: from ? undefined : all.length };
      },
    });
    renderApp(<CalendarView project={7} holidays={[]} onDueMoved={() => undefined} />, { route });
    expect(await screen.findByText(/1050 tasks are due in these weeks: the first 1000 are shown/)).toBeTruthy();
    expect(calls.map((c) => c.search.get("offset"))).toEqual([null, "200", "400", "600", "800"]);
  });

  it("says when nothing is due in the month", async () => {
    narrow();
    open([]);
    expect(await screen.findByText("Nothing is due in March 2027.")).toBeTruthy();
  });
});
