import { focusManager } from "@tanstack/react-query";
import { act, fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { useQuestionItems } from "../features/questions";
import { guardPage } from "../shared/lib/popGuard";
import { Panes } from "../shared/test/panes";
import { fakeApi, renderApp } from "../shared/test/render";
import { Sidebar } from "./Sidebar";
import { WaitingPage } from "./pages/WaitingPage";
import { WaitingWatch } from "./WaitingWatch";

const PROJECT = { id: 3, name: "Website relaunch", color: "blue", unfinished_count: 11 };
const KEY = "orylunex.notify";
type Counts = { project: number | null; waiting: number }[];

let counts: Counts;
let shown: { title: string; options: NotificationOptions; onclick: (() => void) | null }[];
let permission: NotificationPermission;
let answer: NotificationPermission;
let focus: ReturnType<typeof vi.fn>;

/** The parts of the browser's Notification the app uses. */
class FakeNotification {
  static get permission() {
    return permission;
  }
  static requestPermission() {
    permission = answer;
    return Promise.resolve(answer);
  }
  onclick: (() => void) | null = null;
  constructor(
    public title: string,
    public options: NotificationOptions,
  ) {
    shown.push(this);
  }
  close() {
    return undefined;
  }
}

/** The parts of Web Locks the app uses: one holder of a name at a time, or several that share it. */
function fakeLocks() {
  const held: { name: string }[] = [];
  const last = new Map<string, Promise<unknown>>();
  return {
    held,
    query: () => Promise.resolve({ held: [...held] }),
    request(name: string, ...rest: unknown[]) {
      const work = rest.at(-1) as () => Promise<unknown>;
      async function run() {
        const lock = { name };
        held.push(lock);
        try {
          return await work();
        } finally {
          held.splice(held.indexOf(lock), 1);
        }
      }
      if (rest.length > 1) return run();
      const turn = (last.get(name) ?? Promise.resolve()).then(run, run);
      last.set(name, turn);
      return turn;
    },
  };
}
let locks: ReturnType<typeof fakeLocks>;

/** Whether somebody looks at the tab. If not, it is hidden, as behind another tab, unless its window still shows. */
function look(at: boolean, hidden = !at) {
  vi.spyOn(document, "hasFocus").mockReturnValue(at);
  vi.spyOn(document, "hidden", "get").mockReturnValue(hidden);
  focusManager.setFocused(!hidden);
  window.dispatchEvent(new Event(at ? "focus" : "blur"));
}

function open(ui = <WaitingWatch />, route = "/") {
  const calls = fakeApi({
    "GET /api/projects": () => [PROJECT],
    "GET /api/questions/counts": () => counts,
    "GET /api/questions": () => ({ body: [], total: 0 }),
    "GET /api/proposals": () => [],
  });
  // As in the app: what fails is asked again, unless its query says otherwise.
  renderApp(ui, { route }).client.setDefaultOptions({ queries: { retry: 2, staleTime: 5_000 } });
  return (path: string) => calls.filter((c) => c.path === path).length;
}
const pass = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

beforeEach(() => {
  vi.useFakeTimers();
  counts = [{ project: 3, waiting: 1 }];
  shown = [];
  permission = "granted";
  answer = "granted";
  locks = fakeLocks();
  Object.defineProperty(navigator, "locks", { value: locks, configurable: true });
  vi.stubGlobal("Notification", FakeNotification);
  vi.stubGlobal("isSecureContext", true);
  focus = vi.fn();
  vi.stubGlobal("focus", focus);
  look(true);
});
afterEach(() => {
  vi.useRealTimers();
  vi.restoreAllMocks();
  vi.unstubAllGlobals();
  Reflect.deleteProperty(navigator, "locks");
  focusManager.setFocused(undefined);
  localStorage.clear();
});

describe("how much waits", () => {
  const Listed = () => <Panes source={useQuestionItems(3)} />;
  const page = (
    <>
      <Sidebar folded={false} onFold={() => undefined} onShortcuts={() => undefined} onFind={() => undefined} />
      <WaitingWatch />
      <Listed />
    </>
  );

  it("is asked once every 30 seconds, and what is listed loads again only when a count changed", async () => {
    const asked = open(page);
    await pass(1000);
    expect([asked("/api/questions/counts"), asked("/api/questions")]).toEqual([1, 1]);
    await pass(30_000);
    expect([asked("/api/questions/counts"), asked("/api/questions")]).toEqual([2, 1]);
    counts = [{ project: 3, waiting: 2 }];
    await pass(30_000);
    expect([asked("/api/questions/counts"), asked("/api/questions")]).toEqual([3, 2]);
    expect(screen.getByRole("link", { name: "2 waiting in Website relaunch" })).toBeTruthy();
  });

  it("stays right in the title of a hidden tab, which loads its lists only once it is shown", async () => {
    const asked = open(page);
    await pass(1000);
    look(false);
    counts = [{ project: 3, waiting: 2 }];
    await pass(30_000);
    expect(document.title).toMatch(/^\(2\) /);
    expect(asked("/api/questions")).toBe(1);
    look(true);
    await pass(1000);
    expect(asked("/api/questions")).toBe(2);
  });

  it("is asked again in a hidden tab after the server failed", async () => {
    open(page);
    await pass(1000);
    look(false);
    const good = counts;
    const failing = fakeApi({});
    await pass(30_000);
    expect(failing.some((c) => c.path === "/api/questions/counts")).toBe(true);
    counts = [...good, { project: null, waiting: 1 }];
    fakeApi({ "GET /api/questions/counts": () => counts });
    await pass(30_000);
    expect(document.title).toMatch(/^\(2\) /);
  });
});

describe("a notification", () => {
  /** A hidden tab that has seen one thing wait in project 3. */
  async function away() {
    localStorage.setItem(KEY, JSON.stringify({ 3: 1 }));
    open(<WaitingWatch />, "/");
    await pass(1000);
    look(false);
  }

  it("says how much waits and in which project, never what, and opens it", async () => {
    await away();
    counts = [
      { project: 3, waiting: 2 },
      { project: null, waiting: 1 },
    ];
    await pass(31_000);
    expect(shown.map((n) => [n.title, n.options.body])).toEqual([
      ["Website relaunch", "2 things wait for you"],
      ["Home", "1 thing waits for you"],
    ]);
    expect(localStorage.getItem(KEY)).toBe('{"3":2,"none":1}');
    expect(shown[0]?.options.tag).not.toBe(shown[1]?.options.tag);
    // Told once: not again while nothing more comes, nor when less waits.
    counts = [{ project: 3, waiting: 1 }];
    await pass(62_000);
    expect(shown).toHaveLength(2);
    counts = [{ project: 3, waiting: 2 }];
    await pass(31_000);
    expect(shown).toHaveLength(3);
  });

  it("does not come while somebody looks at the tab, nor afterwards for what they saw", async () => {
    localStorage.setItem(KEY, "{}");
    open();
    await pass(1000);
    expect(localStorage.getItem(KEY)).toBe('{"3":1}');
    look(false);
    await pass(62_000);
    expect(shown).toEqual([]);
  });

  it("comes from a window that still shows, once another one has the focus", async () => {
    await away();
    look(false, false);
    counts = [{ project: 3, waiting: 2 }];
    await pass(31_000);
    expect(shown).toHaveLength(1);
  });

  it("does not come while somebody looks at another tab", async () => {
    await away();
    locks.held.push({ name: "orylunex.looked-at" }); // the other tab
    counts = [{ project: 3, waiting: 2 }];
    await pass(31_000);
    expect(localStorage.getItem(KEY)).toBe('{"3":2}');
    expect(shown).toEqual([]);
  });

  it("is held back in the other tabs only while this one has the focus", async () => {
    const lookedAt = () => locks.held.filter((lock) => lock.name === "orylunex.looked-at").length;
    open();
    await pass(1000);
    expect(lookedAt()).toBe(1);
    look(false);
    await pass(0);
    expect(lookedAt()).toBe(0);
    look(true);
    await pass(0);
    expect(lookedAt()).toBe(1);
  });

  it("comes once for all tabs, and for what another tab had not read yet", async () => {
    await away();
    counts = [
      { project: 3, waiting: 2 },
      { project: null, waiting: 1 },
    ];
    await pass(28_000);
    localStorage.setItem(KEY, JSON.stringify({ 3: 2 })); // another tab told of project 3, before the question in Home
    await pass(3_000);
    expect(shown.map((n) => n.title)).toEqual(["Home"]);
  });

  it("does not come, nor break the page, when the browser keeps nothing any more", async () => {
    localStorage.setItem(KEY, "{}");
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("full");
    });
    open(
      <>
        <WaitingWatch />
        <WaitingPage />
      </>,
      "/waiting",
    );
    await pass(1000);
    look(false);
    counts = [{ project: 3, waiting: 2 }];
    await pass(31_000);
    expect(screen.getByRole("heading", { name: "Waiting for you" })).toBeTruthy();
    expect(shown).toEqual([]);
  });

  it("that the browser cannot show after all turns them off", async () => {
    await away();
    vi.stubGlobal(
      "Notification",
      class {
        static permission = "granted";
        constructor() {
          throw new TypeError("Illegal constructor");
        }
      },
    );
    counts = [{ project: 3, waiting: 2 }];
    await pass(31_000);
    expect(localStorage.getItem(KEY)).toBeNull();
  });

  it("does not come while off, or once the browser took its permission back", async () => {
    open();
    await pass(1000);
    look(false);
    counts = [{ project: 3, waiting: 2 }];
    await pass(31_000);
    expect(localStorage.getItem(KEY)).toBeNull();
    localStorage.setItem(KEY, "{}");
    permission = "denied";
    counts = [{ project: 3, waiting: 3 }];
    await pass(31_000);
    expect(shown).toEqual([]);
  });

  it("pressed, opens Waiting for you of its project, but asks first when changes are not saved", async () => {
    localStorage.setItem(KEY, "{}");
    look(false);
    open(
      <>
        <WaitingWatch />
        <WaitingPage />
      </>,
      "/waiting",
    );
    await pass(5000);
    const onLeave = vi.fn();
    const release = guardPage({ onPop: () => undefined, onLeave });
    act(() => shown[0]?.onclick?.());
    expect(onLeave).toHaveBeenCalledWith("/waiting?project=3");
    expect(screen.queryByRole("link", { name: "Website relaunch" })).toBeNull();
    release();
    // A dialog may show a token this once.
    const dialog = document.body.appendChild(document.createElement("dialog"));
    dialog.open = true;
    act(() => shown[0]?.onclick?.());
    await pass(100);
    expect(screen.queryByRole("link", { name: "Website relaunch" })).toBeNull();
    dialog.remove();
    act(() => shown[0]?.onclick?.());
    await pass(100);
    expect(focus).toHaveBeenCalled();
    expect(screen.getByRole("link", { name: "Website relaunch" })).toBeTruthy();
  });
});

describe("the button of the notifications", () => {
  const press = async (name: string) => {
    fireEvent.click(screen.getByRole("button", { name }));
    await pass(100);
  };

  it("turns them on from now on, and off", async () => {
    permission = "default";
    counts = [];
    open(<WaitingPage />, "/waiting");
    await pass(100);
    counts = [{ project: 3, waiting: 1 }]; // since the page was opened
    await press("Turn on notifications");
    expect(localStorage.getItem(KEY)).toBe('{"3":1}');
    await press("Turn off notifications");
    expect(localStorage.getItem(KEY)).toBeNull();
    expect(screen.getByRole("button", { name: "Turn on notifications" })).toBeTruthy();
  });

  it("stays off when what waits cannot be read", async () => {
    open(<WaitingPage />, "/waiting");
    await pass(100);
    fakeApi({});
    await press("Turn on notifications");
    expect(screen.getByRole("alert")).toBeTruthy();
    expect(localStorage.getItem(KEY)).toBeNull();
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Turn on notifications" }).disabled).toBe(false);
  });

  it.each([
    ["the person refuses", () => (answer = "denied"), /did not allow notifications/],
    ["the address is not secure", () => vi.stubGlobal("isSecureContext", false), /need https/],
    [
      "the browser has none",
      () => vi.spyOn(navigator, "userAgent", "get").mockReturnValue("Android"),
      /cannot show notifications/,
    ],
    [
      "nothing can be kept",
      () =>
        vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
          throw new Error("blocked");
        }),
      /keep the choice/,
    ],
  ])("says why when %s", async (_, given, why) => {
    permission = "default";
    given();
    open(<WaitingPage />, "/waiting");
    await pass(100);
    await press("Turn on notifications");
    expect(screen.getByRole("alert").textContent).toMatch(why);
    expect(screen.getByRole("button", { name: "Turn on notifications" })).toBeTruthy();
    expect(localStorage.getItem(KEY)).toBeNull();
  });
});
