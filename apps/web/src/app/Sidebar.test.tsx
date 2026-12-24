import { act, cleanup, fireEvent, render, screen, within } from "@testing-library/react";
import { type NavigateFunction, useNavigate } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { WaitingQuestions } from "../features/questions";
import { keys } from "../shared/api/keys";
import { makeTask } from "../features/tasks/testing";
import { makeSchedule } from "../features/schedules/testing";
import { fakeApi, renderApp } from "../shared/test/render";
import { Shortcuts } from "./Shortcuts";
import { Sidebar } from "./Sidebar";
import { useFoldedSidebar } from "./useFoldedSidebar";

const PROJECT = { id: 3, name: "Website relaunch", color: "blue", unfinished_count: 11 };

function api() {
  fakeApi({
    "GET /api/projects": () => [PROJECT],
    "GET /api/stats": () => ({ open: 9, in_progress: 0, pending: 0, overdue: 2 }),
    "GET /api/trash": () => ({ body: [], total: 0 }),
    "GET /api/trash/schedules": () => ({ body: [], total: 0 }),
    "GET /api/schedules": () => [],
  });
}

function show(folded: boolean, onFold = () => undefined) {
  api();
  renderApp(<Sidebar folded={folded} onFold={onFold} onShortcuts={() => undefined} onFind={() => undefined} />);
  return screen.getByRole("complementary", { name: "Sidebar" });
}

describe("the sidebar", () => {
  afterEach(() => localStorage.clear());

  it("opens the keyboard shortcuts from a small button at its foot, named by its tooltip", () => {
    const sidebar = show(false);
    const button = within(sidebar).getByRole("button", { name: "Keyboard shortcuts" });
    expect(button.textContent).toBe("?");
    expect(button.title).toBe("Keyboard shortcuts (?)");
  });

  it("folds with its button", () => {
    const onFold = vi.fn();
    const sidebar = show(false, onFold);
    expect(sidebar.dataset.folded).toBeUndefined();
    fireEvent.click(within(sidebar).getByRole("button", { name: "Collapse sidebar" }));
    expect(onFold).toHaveBeenCalledOnce();
  });

  it("folded, keeps the name of every link and shows it as a tooltip", async () => {
    const sidebar = show(true);
    expect(sidebar.dataset.folded).toBe("true");
    const project = await within(sidebar).findByRole("link", { name: /Website relaunch/ });
    expect(project.title).toBe("Website relaunch");
    const home = within(sidebar).getByRole("navigation", { name: "Home" });
    expect(within(home).getByRole("link", { name: /^Activity/ }).title).toBe("Activity");
    // A count is read with its meaning, from text (a plain span cannot carry aria-label).
    expect(await within(home).findByRole("link", { name: "Home, 9 open" })).toBeTruthy();
    expect(sidebar.querySelector("span[aria-label]")).toBeNull();
    expect(within(sidebar).getByRole("button", { name: "Expand sidebar" })).toBeTruthy();
  });

  it("opens on Home, the tasks without a project, with its views, which need no project in their address", () => {
    const sidebar = show(false);
    const home = within(sidebar).getByRole("navigation", { name: "Home" });
    const hrefs = within(home)
      .getAllByRole("link")
      .map((link) => link.getAttribute("href"));
    expect(hrefs).toEqual(["/", "/waiting", "/schedules", "/milestones", "/activity"]);
    expect(within(sidebar).queryByRole("link", { name: /^All tasks/ })).toBeNull();
  });

  it("shows the views of the project the page is about, and keeps them open on a page of no project", async () => {
    api();
    let go: NavigateFunction = () => undefined;
    function Driver() {
      go = useNavigate();
      return null;
    }
    renderApp(
      <>
        <Sidebar folded={false} onFold={() => undefined} onShortcuts={() => undefined} onFind={() => undefined} />
        <Driver />
      </>,
      { route: "/projects/3" },
    );
    const navigate = (to: string) => act(() => void go(to));
    const sidebar = screen.getByRole("complementary", { name: "Sidebar" });
    const activity = () =>
      within(sidebar)
        .getAllByRole("link", { name: /^Activity/ })
        .map((link) => link.getAttribute("href"));
    const project = await within(sidebar).findByRole("link", { name: /Website relaunch/ });
    // A project's link opens its tasks; its Overview, the first of its views, opens what the project is.
    expect(project.getAttribute("href")).toBe("/projects/3/tasks");
    expect(activity()).toEqual(["/activity?project=3"]);
    const view = (name: RegExp) => within(sidebar).getByRole("link", { name });
    expect(view(/^Overview/).getAttribute("href")).toBe("/projects/3");
    expect(view(/^Tasks/).getAttribute("href")).toBe("/projects/3/tasks");
    expect(view(/^Overview/).getAttribute("aria-current")).toBe("page");
    navigate("/projects/3/tasks");
    // The view open is current, not the project's link above them.
    expect(project.getAttribute("aria-current")).toBeNull();
    expect(view(/^Tasks/).getAttribute("aria-current")).toBe("page");
    // Its settings come last among its views, apart from those of the app.
    navigate("/projects/3/edit");
    const projects = within(sidebar).getByRole("navigation", { name: "Projects" });
    const settings = within(projects).getByRole("link", { name: "Settings" });
    expect(settings.getAttribute("href")).toBe("/projects/3/edit");
    expect(settings.getAttribute("aria-current")).toBe("page");
    expect(within(projects).getAllByRole("link").at(-1)).toBe(settings);
    expect(view(/^Overview/).getAttribute("aria-current")).toBeNull();

    navigate("/tasks/9");
    expect(activity()).toEqual(["/activity?project=3"]);
    // Without a project, or with project=none, a view is Home's.
    navigate("/activity?project=none");
    expect(activity()).toEqual(["/activity"]);
    const current = () =>
      within(sidebar)
        .getAllByRole("link")
        .filter((link) => link.getAttribute("aria-current"))
        .map((link) => link.getAttribute("href"));
    expect(current()).toEqual(["/activity"]);
    navigate("/activity?project=3");
    expect(current()).toEqual(["/activity?project=3"]);
  });

  const shownIn = { id: 3, name: "Website relaunch", color: "blue" } as const;
  it.each([
    ["a task's page", "/tasks/9", "3"],
    ["a task's form", "/tasks/9/edit", "3"],
    ["a file of a task", "/tasks/9/files/2", "3"],
    ["a task without a project", "/tasks/8", null],
    ["a schedule's page", "/schedules/5", "3"],
    ["the form of a new task", "/tasks/new?type=milestone&project=3", "3"],
    ["the form of a new schedule", "/schedules/new?project=3", "3"],
    ["a page about no project", "/trash", null],
  ])("on %s, opens its project, and creates in it", async (_, route, project) => {
    api();
    renderApp(
      <Sidebar folded={false} onFold={() => undefined} onShortcuts={() => undefined} onFind={() => undefined} />,
      {
        route,
        data: [
          [keys.task(9), makeTask({ id: 9, project: shownIn })],
          [keys.task(8), makeTask({ id: 8, project: null })],
          [keys.schedule(5), makeSchedule({ id: 5, project: shownIn })],
        ],
      },
    );
    const sidebar = screen.getByRole("complementary", { name: "Sidebar" });
    await within(sidebar).findByRole("link", { name: /Website relaunch/ });
    const query = project ? `?project=${project}` : "";
    const href = (name: RegExp) => within(sidebar).getByRole("link", { name }).getAttribute("href");
    expect(href(/^Activity/)).toBe(`/activity${query}`);
    // jsdom lists the links of the closed menu too.
    const menu = sidebar.querySelector("details");
    expect([...(menu?.querySelectorAll("a") ?? [])].map((a) => a.getAttribute("href"))).toEqual([
      `/tasks/new${query}`,
      `/schedules/new${query}`,
      `/tasks/new?type=milestone${query.replace("?", "&")}`,
    ]);
  });

  it("asks for no task itself: the page does", async () => {
    const calls = fakeApi({ "GET /api/projects": () => [PROJECT] });
    renderApp(
      <Sidebar folded={false} onFold={() => undefined} onShortcuts={() => undefined} onFind={() => undefined} />,
      { route: "/tasks/9" },
    );
    expect(await screen.findByRole("link", { name: /Website relaunch/ })).toBeTruthy();
    expect(calls.filter((c) => c.path.startsWith("/api/tasks") || c.path === "/api/schedules/0")).toEqual([]);
  });

  it("unfolded, shows no tooltips: the names are written", async () => {
    const sidebar = show(false);
    expect((await within(sidebar).findByRole("link", { name: /Website relaunch/ })).title).toBe("");
  });
});

describe("the questions that wait", () => {
  afterEach(() => vi.useRealTimers());

  const sidebar = (folded = false) => (
    <Sidebar folded={folded} onFold={() => undefined} onShortcuts={() => undefined} onFind={() => undefined} />
  );
  const SHOP = { ...PROJECT, id: 4, name: "Shop", agents_paused_at: "2026-01-01T00:00:00Z" };
  function waiting(counts: () => { project: number | null; waiting: number }[]) {
    return fakeApi({
      "GET /api/projects": () => [PROJECT, SHOP],
      "GET /api/questions/counts": counts,
      "GET /api/questions": () => ({ body: [], total: 0 }),
    });
  }
  const WAITING = [
    { project: null, waiting: 1 },
    { project: 3, waiting: 3 },
  ];

  it("are marked beside each scope that is not open, with a link to them, and counted in the tab's title", async () => {
    waiting(() => WAITING);
    renderApp(sidebar(), { route: "/projects/4" });
    const mark = await screen.findByRole("link", { name: "3 questions waiting in Website relaunch" });
    expect(mark.getAttribute("href")).toBe("/waiting?project=3");
    expect(screen.getByRole("link", { name: "1 question waiting in Home" }).getAttribute("href")).toBe("/waiting");
    expect(screen.queryByRole("link", { name: /waiting in Shop/ })).toBeNull();
    expect(document.title).toMatch(/^\(4\) /);
    expect(screen.getByRole("button", { name: "Open menu, 4 questions waiting" })).toBeTruthy();
  });

  it("of the open project, are counted at its Waiting for you only", async () => {
    waiting(() => WAITING);
    renderApp(sidebar(), { route: "/projects/3" });
    expect(await screen.findByRole("link", { name: "Waiting for you, 3 waiting" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: /waiting in Website/ })).toBeNull();
    expect(screen.getByRole("link", { name: "1 question waiting in Home" })).toBeTruthy();
  });

  it("folded, are in the name and the tooltip of the project's icon", async () => {
    waiting(() => WAITING);
    renderApp(sidebar(true));
    const project = await screen.findByRole("link", { name: "Website relaunch, 11 open, 3 waiting" });
    expect(project.title).toBe("Website relaunch · 3 questions waiting");
    expect(screen.getByTitle("Waiting for you: 1 question waiting")).toBeTruthy();
    expect(screen.getByTitle("Shop · agents paused")).toBeTruthy();
    expect(screen.queryByRole("link", { name: /questions? waiting in/ })).toBeNull();
  });

  it("show nothing while there are none", async () => {
    waiting(() => []);
    renderApp(sidebar());
    // A project whose agents are paused says so.
    expect(await screen.findByRole("link", { name: "Shop, agents paused, 11 open" })).toBeTruthy();
    expect(screen.queryByRole("link", { name: /waiting in/ })).toBeNull();
    expect(screen.getByRole("button", { name: "Open menu" })).toBeTruthy();
    expect(document.title).not.toMatch(/^\(/);
  });

  it("are asked for once every 30 seconds, and the lists of questions load again only when a count changed", async () => {
    vi.useFakeTimers();
    let counts = [{ project: 3, waiting: 1 }];
    const calls = waiting(() => counts);
    const asked = (path: string) => calls.filter((c) => c.path === path).length;
    renderApp(
      <>
        {sidebar()}
        <WaitingQuestions project={3} />
      </>,
    );
    await act(() => vi.advanceTimersByTimeAsync(1000));
    expect([asked("/api/questions/counts"), asked("/api/questions")]).toEqual([1, 1]);
    await act(() => vi.advanceTimersByTimeAsync(30_000));
    expect([asked("/api/questions/counts"), asked("/api/questions")]).toEqual([2, 1]);
    counts = [{ project: 3, waiting: 2 }];
    await act(() => vi.advanceTimersByTimeAsync(30_000));
    expect([asked("/api/questions/counts"), asked("/api/questions")]).toEqual([3, 2]);
    expect(screen.getByRole("link", { name: "2 questions waiting in Website relaunch" })).toBeTruthy();
  });
});

describe("useFoldedSidebar", () => {
  afterEach(() => localStorage.clear());

  function Probe() {
    const [folded, toggle] = useFoldedSidebar();
    return (
      <button type="button" onClick={toggle}>
        {folded ? "folded" : "unfolded"}
      </button>
    );
  }

  it("keeps the choice for the next visit", () => {
    const first = render(<Probe />);
    fireEvent.click(screen.getByRole("button", { name: "unfolded" }));
    expect(screen.getByRole("button", { name: "folded" })).toBeTruthy();
    first.unmount();
    render(<Probe />);
    expect(screen.getByRole("button", { name: "folded" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "folded" }));
    expect(localStorage.getItem("orylunex-sidebar")).toBeNull();
  });

  it("starts unfolded when the browser blocks storage", () => {
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    render(<Probe />);
    fireEvent.click(screen.getByRole("button", { name: "unfolded" }));
    expect(screen.getByRole("button", { name: "folded" })).toBeTruthy();
    vi.restoreAllMocks();
  });
});

describe("the [ key", () => {
  const press = (wide: boolean, init: KeyboardEventInit = {}) => {
    cleanup(); // one listener at a time
    vi.restoreAllMocks();
    vi.spyOn(window, "matchMedia").mockImplementation(
      (media) => Object.assign(new EventTarget(), { matches: wide, media }) as MediaQueryList,
    );
    const onFold = vi.fn();
    renderApp(<Shortcuts open={false} onOpen={() => undefined} onFind={() => undefined} onFold={onFold} />);
    const typed = fireEvent.keyDown(document.body, { key: "[", ...init });
    return { typed, onFold };
  };
  afterEach(() => {
    vi.restoreAllMocks();
  });

  it("folds or unfolds the sidebar", () => {
    const { typed, onFold } = press(true);
    expect(typed).toBe(false);
    expect(onFold).toHaveBeenCalledOnce();
  });

  it("works where [ is typed with AltGr or Option", () => {
    expect(press(true, { ctrlKey: true, altKey: true, modifierAltGraph: true }).onFold).toHaveBeenCalledOnce();
    expect(press(true, { altKey: true }).onFold).toHaveBeenCalledOnce();
    expect(press(true, { ctrlKey: true }).onFold).not.toHaveBeenCalled(); // Ctrl+[ is not [
  });

  it("does nothing on a small screen, where the sidebar is a drawer", () => {
    const { typed, onFold } = press(false);
    expect(typed).toBe(true);
    expect(onFold).not.toHaveBeenCalled();
  });
});

describe("the trash link", () => {
  it("counts the trash from its totals, loading one item of each list only", async () => {
    const calls = fakeApi({
      "GET /api/projects": () => [],
      "GET /api/stats": () => ({ open: 0, in_progress: 0, pending: 0, overdue: 0 }),
      "GET /api/trash": () => ({ body: [], total: 240 }),
      "GET /api/trash/schedules": () => ({ body: [], total: 1 }),
      "GET /api/schedules": () => [],
    });
    renderApp(
      <Sidebar folded={false} onFold={() => undefined} onShortcuts={() => undefined} onFind={() => undefined} />,
    );
    expect(await screen.findByRole("link", { name: "Trash, 241 in trash" })).toBeTruthy();
    expect(calls.find((c) => c.path === "/api/trash")?.search.get("limit")).toBe("1");
    expect(calls.find((c) => c.path === "/api/trash/schedules")?.search.get("limit")).toBe("1");
  });
});

describe("the schedules link", () => {
  it("counts the active schedules of Home from their total, loading one schedule only", async () => {
    const calls = fakeApi({
      "GET /api/projects": () => [],
      "GET /api/stats": () => ({ open: 0, in_progress: 0, pending: 0, overdue: 0 }),
      "GET /api/trash": () => ({ body: [], total: 0 }),
      "GET /api/trash/schedules": () => ({ body: [], total: 0 }),
      "GET /api/schedules": () => ({ body: [], total: 7 }),
    });
    renderApp(
      <Sidebar folded={false} onFold={() => undefined} onShortcuts={() => undefined} onFind={() => undefined} />,
    );
    expect(await screen.findByRole("link", { name: "Schedules, 7 active" })).toBeTruthy();
    const asked = calls.filter((c) => c.path === "/api/schedules").map((c) => c.search.toString());
    expect(asked).toEqual(["project=none&state=active&limit=1"]);
  });
});
