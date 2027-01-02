import { onlineManager } from "@tanstack/react-query";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Link } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { PRESENCE_EVERY_MS, PRESENCE_WITHIN_MS } from "../../features/team";
import { LIVE_EVERY_MS, useLiveUpdates } from "../../shared/api/liveUpdates";
import { fakeApi, renderApp } from "../../shared/test/render";
import { ActivityPage } from "./ActivityPage";

const task = { id: 7, title: "Build the API" };

const event = (id: number, fields: object = {}) => ({
  id,
  task_id: 7,
  type: "commented",
  changes: { body: `Note ${id}` },
  created_at: "2026-12-10T09:00:00+00:00",
  via: "assistant",
  actor: { id: 2, name: "dev-bot", kind: "agent" },
  task,
  ...fields,
});

const member = (id: number, name: string, fields: object = {}) => ({
  actor: { id, name, kind: id === 1 ? "human" : "agent" },
  working_on: [],
  in_progress: 0,
  unfinished: 0,
  done_today: 0,
  waiting_questions: 0,
  last_activity: null,
  ...fields,
});

const team = [
  member(1, "Me"),
  member(2, "dev-bot", {
    working_on: [task],
    in_progress: 4,
    unfinished: 5,
    done_today: 2,
    waiting_questions: 1,
    last_activity: event(30),
  }),
];

/** The page as the layout shows it: the layout asks for the news. */
function LiveActivityPage() {
  useLiveUpdates();
  return <ActivityPage />;
}

/** Opens the cards of who works there. */
const choose = async () => fireEvent.click(await screen.findByRole("button", { name: "Everybody" }));

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("ActivityPage", () => {
  it("shows each actor's work, and the activity of one of them", async () => {
    const calls = fakeApi({
      "GET /api/team": () => team,
      "GET /api/actors": () => team.map((m) => m.actor),
      "GET /api/projects": () => [{ id: 3, name: "Web", color: "blue", description: "A site" }],
      "GET /api/activity/latest": () => ({ id: 30 }),
      "GET /api/activity": ({ search }) => {
        const before = Number(search.get("before") ?? 31);
        // Full pages of 30 down to event 1.
        return Array.from({ length: Math.min(30, before - 1) }, (_, i) => event(before - 1 - i));
      },
    });
    renderApp(<ActivityPage />, { route: "/activity" });

    await choose();
    const dev = await screen.findByRole("listitem", { name: /^dev-bot/ });
    expect(dev.textContent).toContain("In progress4");
    expect(dev.textContent).toContain("Done today2");
    expect(dev.textContent).toContain("and 3 more in progress");
    expect(screen.getByRole("link", { name: "1 waiting" }).getAttribute("href")).toBe("/waiting");
    expect(dev.textContent).toContain("Commented on #7 Build the API");

    expect(await screen.findByText("Note 30")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Show older activity" }));
    expect(await screen.findByText("Note 1")).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Show older activity" })).toBeNull();
    const pages = calls.filter((c) => c.path === "/api/activity");
    expect(pages.map((c) => c.search.get("before"))).toEqual([null, "1"]);

    const toggle = within(dev).getByRole("button", { name: "Show activity of dev-bot" });
    fireEvent.click(toggle);
    const lastActivity = () => calls.filter((c) => c.path === "/api/activity").at(-1)?.search;
    await waitFor(() => expect(lastActivity()?.get("actor")).toBe("2"));
    // The cards close, and the button names who is chosen.
    expect(toggle.isConnected).toBe(false);
    fireEvent.click(await screen.findByRole("button", { name: "dev-bot" }));
    expect((await screen.findByRole("button", { name: "Show activity of dev-bot" })).getAttribute("aria-pressed")).toBe(
      "true",
    );
  });

  it("says when no agent joined yet", async () => {
    fakeApi({
      "GET /api/team": () => [member(1, "Me")],
      "GET /api/projects": () => [],
      "GET /api/activity/latest": () => ({ id: 0 }),
      "GET /api/activity": () => [],
    });
    renderApp(<ActivityPage />, { route: "/activity" });
    await choose();
    expect(await screen.findByText("No agent yet.")).toBeTruthy();
    // The person adds an agent in the settings; it no longer joins by connecting.
    expect(screen.getByRole("link", { name: "Settings → Agents" }).getAttribute("href")).toBe("/settings/agents");
    expect(screen.getByRole("listitem", { name: /^Me/ })).toBeTruthy();
    expect(await screen.findByText("No activity yet.")).toBeTruthy();
  });

  it("shows the activity by day, one line per event under its task, and narrows it to one kind", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true, toFake: ["Date"] });
    vi.setSystemTime(new Date("2026-12-18T12:00:00"));
    const at = (day: string, time: string) => new Date(`${day}T${time}`).toISOString();
    const described = (id: number, created_at: string) =>
      event(id, { type: "updated", changes: { description: { from: 1, to: 2 + id } }, created_at });
    const calls = fakeApi({
      "GET /api/team": () => team,
      "GET /api/projects": () => [],
      "GET /api/activity/latest": () => ({ id: 30 }),
      "GET /api/activity": ({ search }) =>
        search.get("kind") === "comments"
          ? [event(5, { created_at: at("2026-12-18", "09:00:00") })]
          : [
              described(5, at("2026-12-18", "09:00:00")),
              described(4, at("2026-12-18", "08:00:00")),
              described(3, at("2026-12-18", "07:00:00")),
              described(2, at("2026-12-17", "09:00:00")),
              described(1, at("2026-12-14", "09:00:00")),
            ],
    });
    renderApp(<ActivityPage />, { route: "/activity" });

    const today = await screen.findByRole("region", { name: "Today" });
    // Three edits in a row of one task's description by one actor: one line, counted, under the task.
    expect(within(today).getAllByRole("link", { name: "#7 Build the API" })).toHaveLength(1);
    expect(within(today).getByText("×3")).toBeTruthy();
    expect(within(today).getByText("dev-bot")).toBeTruthy();
    expect(screen.getByRole("region", { name: "Yesterday" })).toBeTruthy();
    expect(screen.getAllByRole("region", { name: /Dec/ })).toHaveLength(1);

    const show = screen.getByRole("group", { name: "Show" });
    expect(within(show).getByRole("button", { name: "Everything" }).getAttribute("aria-pressed")).toBe("true");
    fireEvent.click(within(show).getByRole("button", { name: "Talk" }));
    expect(await screen.findByText("Note 5")).toBeTruthy();
    expect(
      calls
        .filter((c) => c.path === "/api/activity")
        .at(-1)
        ?.search.get("kind"),
    ).toBe("comments");
    expect(within(show).getByRole("button", { name: "Talk" }).getAttribute("aria-pressed")).toBe("true");
    expect(screen.queryByText("×3")).toBeNull();
  });

  it("loads older events when the end of the activity comes into view", async () => {
    let show: (() => void) | undefined;
    vi.stubGlobal(
      "IntersectionObserver",
      class {
        constructor(private seen: (entries: { isIntersecting: boolean }[]) => void) {}
        observe() {
          show = () => this.seen([{ isIntersecting: true }]);
        }
        disconnect() {
          show = undefined;
        }
      },
    );
    fakeApi({
      "GET /api/team": () => team,
      "GET /api/projects": () => [],
      "GET /api/activity/latest": () => ({ id: 30 }),
      "GET /api/activity": ({ search }) => {
        const before = Number(search.get("before") ?? 61);
        return Array.from({ length: Math.min(30, before - 1) }, (_, i) => event(before - 1 - i));
      },
    });
    renderApp(<ActivityPage />, { route: "/activity" });
    expect(await screen.findByText("Note 60")).toBeTruthy();
    expect(screen.queryByText("Note 1")).toBeNull();
    act(() => show?.());
    expect(await screen.findByText("Note 1")).toBeTruthy();
  });

  it("does not keep asking for older events when they fail to load", async () => {
    // As in a browser: a new observer tells at once whether its target is in view.
    vi.stubGlobal(
      "IntersectionObserver",
      class {
        constructor(private seen: (entries: { isIntersecting: boolean }[]) => void) {}
        observe() {
          queueMicrotask(() => this.seen([{ isIntersecting: true }]));
        }
        disconnect() {}
      },
    );
    const calls = fakeApi({
      "GET /api/team": () => team,
      "GET /api/projects": () => [],
      "GET /api/activity/latest": () => ({ id: 30 }),
      "GET /api/activity": ({ search }) =>
        search.get("before")
          ? { status: 400, body: { detail: "No" } }
          : Array.from({ length: 30 }, (_, i) => event(30 - i)),
    });
    renderApp(<ActivityPage />, { route: "/activity" });
    expect(await screen.findByText("Note 30")).toBeTruthy();
    await new Promise((done) => setTimeout(done, 300));
    expect(calls.filter((c) => c.search.get("before")).length).toBe(1);
    // The button still asks again.
    fireEvent.click(screen.getByRole("button", { name: "Show older activity" }));
    await waitFor(() => expect(calls.filter((c) => c.search.get("before")).length).toBe(2));
  });

  it("adds what is new on top when something was recorded, asking only for the newest event meanwhile", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let latest = 30;
    const calls = fakeApi({
      "GET /api/team": () => team,
      "GET /api/projects": () => [],
      "GET /api/activity/latest": () => ({ id: latest }),
      "GET /api/activity": ({ search }) => {
        const after = search.get("after");
        if (after === null) return Array.from({ length: 30 }, (_, i) => event(latest - i));
        return Array.from({ length: latest - Number(after) }, (_, i) => event(latest - i));
      },
    });
    renderApp(<LiveActivityPage />, { route: "/activity" });
    expect(await screen.findByText("Note 30")).toBeTruthy();
    const count = (path: string) => calls.filter((c) => c.path === path).length;
    await choose();
    const teams = count("/api/team");

    await act(() => vi.advanceTimersByTimeAsync(LIVE_EVERY_MS));
    expect([count("/api/team"), count("/api/activity")]).toEqual([teams, 1]);

    latest = 31;
    await act(() => vi.advanceTimersByTimeAsync(LIVE_EVERY_MS));
    expect(await screen.findByText("Note 31")).toBeTruthy();
    expect(screen.getByText("Note 1")).toBeTruthy(); // the page shown is kept
    expect(calls.filter((c) => c.path === "/api/activity").map((c) => c.search.get("after"))).toEqual([null, "30"]);
    expect(count("/api/team")).toBe(teams + 1);

    // As many new events as a page: there may be more between them and those shown, so the feed starts again.
    latest = 61;
    await act(() => vi.advanceTimersByTimeAsync(LIVE_EVERY_MS));
    expect(await screen.findByText("Note 61")).toBeTruthy();
    await waitFor(() => expect(screen.queryByText("Note 1")).toBeNull());
    expect(calls.filter((c) => c.path === "/api/activity").map((c) => c.search.get("after"))).toEqual([
      null,
      "30",
      "31",
      null,
    ]);
  });

  it("shows each agent's state, asked again every 30 seconds though nothing was recorded", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    vi.setSystemTime(new Date("2026-12-10T09:00:00Z"));
    let states = [
      { actor_id: 2, state: "waiting", seen_at: "2026-12-10T08:58:00+00:00", seen_minutes: 2, has_work: true },
    ];
    const calls = fakeApi({
      "GET /api/team": () => [...team, member(3, "test-bot")],
      "GET /api/projects": () => [],
      "GET /api/team/presence": () => states,
      "GET /api/activity/latest": () => ({ id: 30 }),
      "GET /api/activity": () => [],
    });
    renderApp(<ActivityPage />, { route: "/activity" });
    await choose();
    const dev = await screen.findByRole("listitem", { name: /^dev-bot/ });
    await waitFor(() => expect(dev.textContent).toContain("State: Waiting · Seen 2 min ago"));
    expect(within(dev).getByText("Waiting").className).not.toContain("text-warning");
    expect(screen.getByRole("listitem", { name: /^Me/ }).textContent).not.toContain("State:");
    expect(screen.getByRole("listitem", { name: /^test-bot/ }).textContent).not.toContain("State:");

    // The age is the server's: this browser's clock is an hour off.
    vi.setSystemTime(new Date("2026-12-10T10:00:00Z"));
    states = [
      { actor_id: 2, state: "not_seen", seen_at: "2026-12-10T08:58:00+00:00", seen_minutes: 3, has_work: true },
      { actor_id: 3, state: "working", seen_at: "2026-12-10T09:00:00+00:00", seen_minutes: 0, has_work: false },
    ];
    await act(() => vi.advanceTimersByTimeAsync(PRESENCE_EVERY_MS));
    await waitFor(() => expect(dev.textContent).toContain("Not seen, work waits for it · Seen 3 min ago"));
    expect(within(dev).getByText("Not seen").className).toContain("text-warning");
    const tester = screen.getByRole("listitem", { name: /^test-bot/ });
    expect(tester.textContent).toContain("State: Working · Seen 0 min ago");
    expect(calls.filter((c) => c.path === "/api/team/presence").length).toBeGreaterThanOrEqual(2);
    expect(calls.filter((c) => c.path === "/api/team").length).toBe(1); // no event: the team is not asked again
  });

  it("warns of no agent that has nothing to do, and shows no state it cannot read", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let down = false;
    const calls = fakeApi({
      "GET /api/team": () => team,
      "GET /api/projects": () => [{ id: 3, name: "Web", color: "blue", description: "A site" }],
      "GET /api/team/presence": () =>
        down
          ? { status: 400, body: { detail: "No" } }
          : [{ actor_id: 2, state: "not_seen", seen_at: null, seen_minutes: null, has_work: false }],
      "GET /api/activity/latest": () => ({ id: 30 }),
      "GET /api/activity": () => [],
    });
    renderApp(<ActivityPage />, { route: "/activity?project=3" });
    await choose();
    const dev = await screen.findByRole("listitem", { name: /^dev-bot/ });
    expect((await within(dev).findByText("Not seen")).className).not.toContain("text-warning");
    expect(dev.textContent).not.toContain("min ago");
    expect(calls.find((c) => c.path === "/api/team/presence")?.search.get("project")).toBe("3");

    down = true;
    await act(() => vi.advanceTimersByTimeAsync(PRESENCE_EVERY_MS));
    expect(await screen.findByText("The agents' states could not be read.")).toBeTruthy();
    expect(within(dev).queryByText("Not seen")).toBeNull();
    down = false;
    await act(() => vi.advanceTimersByTimeAsync(PRESENCE_EVERY_MS));
    expect(await within(dev).findByText("Not seen")).toBeTruthy();
    expect(screen.queryByText("The agents' states could not be read.")).toBeNull();
  });

  it.each(["offline", "no answer"])("shows no state read before when there is none now: %s", async (why) => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    fakeApi({
      "GET /api/team": () => team,
      "GET /api/projects": () => [],
      "GET /api/team/presence": () => [
        { actor_id: 2, state: "working", seen_at: "2026-12-10T09:00:00+00:00", seen_minutes: 0, has_work: true },
      ],
      "GET /api/activity/latest": () => ({ id: 30 }),
      "GET /api/activity": () => [],
    });
    renderApp(<ActivityPage />, { route: "/activity" });
    await choose();
    const dev = await screen.findByRole("listitem", { name: /^dev-bot/ });
    expect(await within(dev).findByText("Working")).toBeTruthy();
    try {
      if (why === "offline") act(() => onlineManager.setOnline(false));
      else
        vi.stubGlobal(
          "fetch",
          (_: string, init: RequestInit) =>
            new Promise((_done, refuse) => init.signal?.addEventListener("abort", () => refuse(new Error("aborted")))),
        );
      await act(() => vi.advanceTimersByTimeAsync(PRESENCE_EVERY_MS + PRESENCE_WITHIN_MS));
      expect(await screen.findByText("The agents' states could not be read.")).toBeTruthy();
      expect(within(dev).queryByText("Working")).toBeNull();
    } finally {
      act(() => onlineManager.setOnline(true));
    }
  });

  it("says that a project without a description gives its project manager nothing to plan", async () => {
    let description = "";
    const lead = { id: 2, disabled: false };
    const serve = (team: object) =>
      fakeApi({
        "GET /api/team": () => [member(2, "pm-bot")],
        "GET /api/projects": () => [{ id: 3, name: "Web", color: "blue", description }],
        "GET /api/projects/3/team": () => team,
        "GET /api/activity/latest": () => ({ id: 0 }),
        "GET /api/activity": () => [],
      });
    const show = () => renderApp(<ActivityPage />, { route: "/activity?project=3", path: "/activity" });
    serve({ lead, teammates: [] });
    const first = show();
    expect((await screen.findByRole("link", { name: "Write what to build" })).getAttribute("href")).toBe("/projects/3");
    first.unmount();
    // Nobody plans there: nothing is missing.
    const calls = serve({ lead: null, teammates: [{ id: 3, disabled: false }] });
    const second = show();
    await waitFor(() => expect(calls.some((c) => c.path === "/api/projects/3/team")).toBe(true));
    await screen.findByText("No activity yet.");
    expect(screen.queryByRole("link", { name: "Write what to build" })).toBeNull();
    second.unmount();
    description = "A site";
    const described = serve({ lead, teammates: [] });
    show();
    await screen.findByText("No activity yet.");
    await screen.findByRole("link", { name: "Web" });
    expect(described.some((c) => c.path === "/api/projects/3/team")).toBe(false);
  });

  it("shows the work and the activity of one project, or of Home, by its address", async () => {
    const calls = fakeApi({
      "GET /api/team": () => [member(1, "Me")],
      "GET /api/projects": () => [{ id: 3, name: "Web", color: "blue", description: "A site" }],
      "GET /api/activity/latest": () => ({ id: 0 }),
      "GET /api/activity": () => [],
    });
    const page = (
      <>
        <Link to="/activity">Of Home</Link>
        <ActivityPage />
      </>
    );
    renderApp(page, { route: "/activity?project=3", path: "/activity" });
    await choose();
    expect(await screen.findByText("No activity yet.")).toBeTruthy();
    const asked = (path: string) => calls.filter((c) => c.path === path).map((c) => c.search.get("project"));
    expect([asked("/api/team"), asked("/api/activity")]).toEqual([["3"], ["3"]]);
    const crumbs = screen.getByRole("navigation", { name: "Breadcrumb" });
    expect((await within(crumbs).findByRole("link", { name: "Web" })).getAttribute("href")).toBe("/projects/3");

    // The sidebar goes from one team to another: the page has no list of projects of its own.
    expect(screen.queryByRole("combobox")).toBeNull();
    fireEvent.click(screen.getByRole("link", { name: "Of Home" }));
    await waitFor(() => expect(asked("/api/team").at(-1)).toBe("none"));
    await waitFor(() => expect(asked("/api/activity").at(-1)).toBe("none"));
  });
});
