import { createEvent, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { keys } from "../../../shared/api/keys";
import { fakeApi, renderApp } from "../../../shared/test/render";
import { DEV_STATUSES, makeProject } from "../../projects/testing";
import type { ProjectStatus } from "../../projects";
import { TaskBoard } from "./TaskBoard";
import { makeTask } from "../testing";
import type { Task } from "../types";

const info = (s: ProjectStatus) => ({ id: s.id, name: s.name, color: s.color, category: s.category });
const [todo, , review, , done] = DEV_STATUSES as [
  ProjectStatus,
  ProjectStatus,
  ProjectStatus,
  ProjectStatus,
  ProjectStatus,
];

const design = makeTask({ id: 1, title: "Design", project_id: 1, status_id: todo.id, status_info: info(todo) });
const build = makeTask({
  id: 2,
  title: "Build",
  project_id: 1,
  status_id: todo.id,
  status_info: info(todo),
  blocked_by: { total: 1, open: 1 },
});

/** A fake API whose task list answers by `status_id` or `status`, from `tasks`. */
function api(tasks: Task[]) {
  return fakeApi({
    "GET /api/tasks": ({ search }) => {
      const statusId = Number(search.get("status_id"));
      const items = tasks.filter((t) => (statusId ? t.status_id === statusId : t.status === search.get("status")));
      return { body: items, total: items.length };
    },
    "PATCH /api/tasks/1": ({ body }) => ({ ...design, ...(body as object), version: 2 }),
  });
}

/** A DataTransfer for fireEvent (jsdom has none). */
function dataTransfer() {
  const data = new Map<string, string>();
  return {
    setData: (type: string, value: string) => void data.set(type, value),
    getData: (type: string) => data.get(type) ?? "",
    get types() {
      return [...data.keys()];
    },
    dropEffect: "none",
    effectAllowed: "all",
  };
}

function drag(title: string, column: string) {
  const card = screen.getByText(title).closest("li")!;
  const target = screen.getByRole("region", { name: column });
  const transfer = dataTransfer();
  fireEvent.dragStart(card, { dataTransfer: transfer });
  fireEvent.dragEnter(target, { dataTransfer: transfer });
  const accepted = !fireEvent.dragOver(target, { dataTransfer: transfer }); // false: the column called preventDefault
  const hint = target.title;
  if (accepted) fireEvent.drop(target, { dataTransfer: transfer });
  fireEvent.dragEnd(card, { dataTransfer: transfer });
  return { accepted, hint };
}

const projects: [readonly unknown[], unknown] = [keys.projects, [makeProject()]];

describe("TaskBoard", () => {
  it("has one column per project status, with the category above the first of each unless it says the same", async () => {
    api([design, build]);
    renderApp(<TaskBoard filter={{ project: 1 }} statuses={DEV_STATUSES} showProject={false} />, { data: [projects] });
    const columns = screen.getAllByRole("region");
    expect(columns.map((c) => c.getAttribute("aria-label"))).toEqual([
      "To do",
      "In progress",
      "Review",
      "On hold",
      "Done",
    ]);
    // "Done" alone in its category, named as it: the caption would say it twice. "In progress" heads Review too.
    expect(columns.map((c) => c.querySelector("p")!.textContent)).toEqual(["Open", "In progress", "", "Pending", ""]);
    await within(columns[0]!).findByText("Design");
  });

  it("keeps the status menu of a card that waits for a date in view: the column does not say the date", async () => {
    const hold = DEV_STATUSES.find((s) => s.category === "pending") as ProjectStatus;
    const waiting = makeTask({
      id: 3,
      title: "Wait",
      project_id: 1,
      status: "pending",
      status_id: hold.id,
      status_info: info(hold),
      resume_on: "2099-01-05",
    });
    api([design, waiting]);
    renderApp(<TaskBoard filter={{ project: 1 }} statuses={DEV_STATUSES} showProject={false} />, { data: [projects] });
    const menu = (title: string) =>
      within(screen.getByText(title).closest("li") as HTMLElement).getByRole("combobox", { name: "Status" });
    await screen.findByText("Wait");
    // Quiet (shown on hover or focus) where the column names it all; in view with a resume date.
    expect(menu("Design").closest(".hidden")).not.toBeNull();
    expect(menu("Wait").closest(".hidden")).toBeNull();
  });

  it("has one column per category for all tasks", () => {
    api([]);
    renderApp(<TaskBoard filter={{}} showProject />, { data: [projects] });
    expect(screen.getAllByRole("region").map((c) => c.getAttribute("aria-label"))).toEqual([
      "Open",
      "In progress",
      "Pending",
      "Done",
    ]);
  });

  it("moves a card to the status of the column it is dropped on", async () => {
    const calls = api([design, build]);
    renderApp(<TaskBoard filter={{ project: 1 }} statuses={DEV_STATUSES} showProject={false} />, { data: [projects] });
    await screen.findByText("Design");
    expect(drag("Design", "Review")).toEqual({ accepted: true, hint: "" });
    await waitFor(() =>
      expect(calls.find((c) => c.method === "PATCH")?.body).toEqual({ status_id: review.id, version: 1 }),
    );
  });

  it("refuses a blocked task in a done column and says why", async () => {
    const calls = api([design, build]);
    renderApp(<TaskBoard filter={{ project: 1 }} statuses={DEV_STATUSES} showProject={false} />, { data: [projects] });
    await screen.findByText("Build");
    expect(drag("Build", done.name)).toEqual({ accepted: false, hint: "Blocked: finish its blocking tasks first" });
    expect(calls.some((c) => c.method === "PATCH")).toBe(false);
  });

  it("refuses a milestone in an in-progress column", async () => {
    api([
      makeTask({
        id: 3,
        title: "Launch",
        type: "milestone",
        project_id: 1,
        status_id: todo.id,
        status_info: info(todo),
      }),
    ]);
    renderApp(<TaskBoard filter={{ project: 1 }} statuses={DEV_STATUSES} showProject={false} />, { data: [projects] });
    await screen.findByText("Launch");
    expect(drag("Launch", "Review")).toEqual({ accepted: false, hint: "A milestone is never in progress" });
  });

  it("loads more cards of one column, and links the done tasks to the list", async () => {
    const many = Array.from({ length: 60 }, (_, i) => makeTask({ id: i + 1, title: `Open ${i + 1}` }));
    const finished = Array.from({ length: 40 }, (_, i) =>
      makeTask({ id: i + 101, title: `Done ${i}`, status: "done" }),
    );
    fakeApi({
      "GET /api/tasks": ({ search }) => {
        const items = { open: many, done: finished }[search.get("status") ?? ""] ?? [];
        const from = Number(search.get("offset") ?? 0);
        return { body: items.slice(from, from + Number(search.get("limit"))), total: items.length };
      },
    });
    renderApp(<TaskBoard filter={{ q: "x" }} showProject />, { data: [projects], route: "/?view=board&q=x" });
    const open = within(screen.getByRole("region", { name: "Open" }));
    fireEvent.click(await open.findByRole("button", { name: "Show more" }));
    expect(await open.findByText("Open 60")).toBeTruthy();
    expect(open.queryByRole("button", { name: "Show more" })).toBeNull();
    const done = within(screen.getByRole("region", { name: "Done" }));
    expect(await done.findAllByRole("listitem")).toHaveLength(30);
    expect(done.getByRole("link", { name: "See all in the list" }).getAttribute("href")).toBe("/?q=x&status=done");
  });
});

describe("TaskBoard in the manual order", () => {
  const filter = { project: 1, sort: "manual", order: "asc" } as const;
  const CARD = 100;

  /** The server's side: the tasks in their order, and a move that changes it. */
  function server(refuse = false) {
    let tasks = ["A", "B", "C", "D"].map((title, i) => {
      const status = i < 3 ? todo : review;
      return makeTask({ id: i + 1, title, project_id: 1, status_id: status.id, status_info: info(status) });
    });
    const move =
      (id: number) =>
      ({ body }: { body: unknown }) => {
        if (refuse) return { status: 422, body: { detail: "The task next to the new place is no longer there." } };
        const { before, after, status_id } = body as { before?: number; after?: number; status_id?: number };
        const status = DEV_STATUSES.find((s) => s.id === status_id);
        const moved = tasks
          .filter((t) => t.id === id)
          .map((t) => (status ? { ...t, status_id, status_info: info(status) } : t));
        const rest = tasks.filter((t) => t.id !== id);
        const at = rest.findIndex((t) => t.id === (before ?? after)) + (after ? 1 : 0);
        tasks = [...rest.slice(0, at), ...moved, ...rest.slice(at)] as Task[];
        return { body: moved[0] };
      };
    return fakeApi({
      "GET /api/tasks": ({ search }) => {
        const items = tasks.filter((t) => t.status_id === Number(search.get("status_id")));
        return { body: items, total: items.length };
      },
      ...Object.fromEntries([1, 2, 3, 4].map((id) => [`POST /api/tasks/${id}/move`, move(id)])),
    });
  }

  /** Gives the cards of a column a height, as jsdom has no layout: card i is from i * CARD to (i + 1) * CARD. */
  function layOut(column: HTMLElement) {
    within(column)
      .getAllByRole("listitem")
      .forEach((item, i) => {
        item.getBoundingClientRect = () => new DOMRect(0, i * CARD, 200, CARD);
      });
  }

  const region = (name: string) => screen.getByRole("region", { name });
  const titles = (name: string) =>
    within(region(name))
      .getAllByRole("link")
      .map((l) => l.textContent);

  async function board(refuse = false) {
    const calls = server(refuse);
    renderApp(<TaskBoard filter={filter} statuses={DEV_STATUSES} showProject={false} />, { data: [projects] });
    await screen.findByText("A");
    await screen.findByText("D");
    return { calls, moves: () => calls.filter((c) => c.method !== "GET").map((c) => [c.path, c.body]) };
  }

  /** jsdom has no DragEvent, so its drag events carry no pointer position. */
  const at = (event: Event, y: number) => Object.defineProperty(event, "clientY", { value: y });

  /** Drags a card to the height `y` of a column; returns whether a line showed where it would go. */
  function dragTo(title: string, column: string, y: number) {
    const card = screen.getByText(title).closest("li");
    if (!card) throw new Error("no card");
    const target = region(column);
    layOut(target);
    const transfer = dataTransfer();
    fireEvent.dragStart(card, { dataTransfer: transfer });
    fireEvent(target, at(createEvent.dragOver(target, { dataTransfer: transfer }), y));
    const line = screen.queryByTestId("drop-line") !== null;
    fireEvent(target, at(createEvent.drop(target, { dataTransfer: transfer }), y));
    fireEvent.dragEnd(card, { dataTransfer: transfer });
    return line;
  }

  it("puts a card between two others of its column, at once", async () => {
    const { moves } = await board();
    expect(dragTo("C", "To do", CARD * 0.9)).toBe(true);
    expect(titles("To do")).toEqual(["A", "C", "B"]);
    expect(screen.queryByTestId("drop-line")).toBeNull();
    await waitFor(() => expect(moves()).toEqual([["/api/tasks/3/move", { before: 2 }]]));
    await waitFor(() => expect(screen.getByText("C").closest("li")?.getAttribute("aria-busy")).toBe("false"));
    expect(titles("To do")).toEqual(["A", "C", "B"]);
  });

  it("does nothing when a card is dropped where it is", async () => {
    const { moves } = await board();
    expect(dragTo("B", "To do", CARD * 0.9)).toBe(false);
    expect(dragTo("B", "To do", CARD * 2.1)).toBe(false);
    expect(moves()).toEqual([]);
  });

  it("changes the status and the place together in another column", async () => {
    const { moves } = await board();
    expect(dragTo("A", "Review", CARD * 5)).toBe(true);
    expect(titles("Review")).toEqual(["D", "A"]);
    await waitFor(() =>
      expect(moves()).toEqual([["/api/tasks/1/move", { after: 4, status_id: review.id, version: 1 }]]),
    );
    expect(await screen.findByText(`Status: ${review.name}`)).toBeTruthy();
  });

  it("only changes the status in Done, which keeps its own order", async () => {
    const { calls } = await board();
    const patched = () => calls.filter((c) => c.method === "PATCH").map((c) => c.body);
    dragInto(done.name);
    await waitFor(() => expect(patched()).toEqual([{ status_id: done.id, version: 1 }]));

    function dragInto(column: string) {
      const transfer = dataTransfer();
      const card = screen.getByText("A").closest("li");
      if (!card) throw new Error("no card");
      fireEvent.dragStart(card, { dataTransfer: transfer });
      fireEvent.dragOver(region(column), { dataTransfer: transfer });
      fireEvent.drop(region(column), { dataTransfer: transfer });
      fireEvent.dragEnd(card, { dataTransfer: transfer });
    }
  });

  it("moves a card with its buttons, keeps the focus there and says what happened", async () => {
    const { moves } = await board();
    const down = screen.getByRole("button", { name: 'Move "A" down' });
    down.focus();
    fireEvent.click(down);
    expect(titles("To do")).toEqual(["B", "A", "C"]);
    await screen.findByText('"A" moved down');
    expect(moves()).toEqual([["/api/tasks/1/move", { after: 2 }]]);
    expect(document.activeElement?.getAttribute("aria-label")).toBe('Move "A" down');
    await waitFor(() =>
      expect(screen.getByRole("button", { name: 'Move "A" up' }).getAttribute("aria-disabled")).toBe("false"),
    );
    fireEvent.click(screen.getByRole("button", { name: 'Move "A" up' }));
    await screen.findByText('"A" moved up');
    expect(titles("To do")).toEqual(["A", "B", "C"]);
  });

  it("has nowhere to go at the ends of a column", async () => {
    const { moves } = await board();
    fireEvent.click(screen.getByRole("button", { name: 'Move "A" up' }));
    fireEvent.click(screen.getByRole("button", { name: 'Move "C" down' }));
    expect(moves()).toEqual([]);
  });

  it("puts the card back and says why when the server refuses", async () => {
    await board(true);
    dragTo("C", "To do", 1);
    expect(titles("To do")).toEqual(["C", "A", "B"]);
    await screen.findByText(/no longer there/);
    await waitFor(() => expect(titles("To do")).toEqual(["A", "B", "C"]));
  });

  it("has no buttons and no places in another order", async () => {
    const calls = server();
    renderApp(<TaskBoard filter={{ project: 1, sort: "due" }} statuses={DEV_STATUSES} showProject={false} />, {
      data: [projects],
    });
    await screen.findByText("A");
    expect(screen.queryByRole("button", { name: /^Move/ })).toBeNull();
    expect(dragTo("C", "To do", 1)).toBe(false);
    expect(calls.some((c) => c.method !== "GET")).toBe(false);
  });
});
