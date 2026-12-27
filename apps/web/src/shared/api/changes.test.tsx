import { focusManager, useQuery } from "@tanstack/react-query";
import { act } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { nowMs } from "../lib/orgDate";
import { fakeApi, renderApp } from "../test/render";
import { SELDOM_EVERY_MS, SILENCE_MS } from "./changes";
import { invalidateAll, keys } from "./keys";
import { LIVE_EVERY_MS, useLiveUpdates } from "./liveUpdates";

const RING = "event: changed\ndata:\n\n";

/** One stream the page opened: what the server says on it. */
interface Stream {
  say: (text: string) => void;
  end: () => void;
  signal: AbortSignal;
}
let streams: Stream[];
let latest: number;
let refused: boolean;
let trashAnswer: Promise<string>;
let reads: Record<
  "task" | "sessions" | "presence" | "counts" | "questions" | "settings" | "trash" | "proposal",
  number
>;

function stream(place: number): Stream {
  const found = streams[place];
  if (!found) throw new Error(`stream ${place} was not opened`);
  return found;
}

const read = (name: keyof typeof reads) => () => {
  reads[name] += 1;
  return Promise.resolve(name);
};

function Screen() {
  useLiveUpdates();
  useQuery({ queryKey: keys.task(1), queryFn: read("task") });
  useQuery({ queryKey: keys.agentSessions, queryFn: read("sessions") });
  useQuery({ queryKey: keys.presence(), queryFn: read("presence") });
  useQuery({ queryKey: keys.questionCounts, queryFn: read("counts") });
  useQuery({ queryKey: keys.waitingQuestions(), queryFn: read("questions") });
  useQuery({ queryKey: keys.proposal(1), queryFn: read("proposal") });
  useQuery({ queryKey: keys.settings, queryFn: read("settings") });
  useQuery({ queryKey: keys.trashCount, queryFn: () => read("trash")().then(() => trashAnswer) });
  return null;
}

const wait = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

/** The fake API, with streams for `/api/changes`. */
function serve() {
  const calls = fakeApi({ "GET /api/activity/latest": () => ({ id: latest }) });
  const others = globalThis.fetch;
  vi.stubGlobal("fetch", (path: string, init: RequestInit = {}) => {
    if (path !== "/api/changes" || refused) return others(path, init);
    const encoder = new TextEncoder();
    const body = new ReadableStream<Uint8Array>({
      start(out) {
        init.signal?.addEventListener("abort", () => out.error(new DOMException("Aborted", "AbortError")));
        streams.push({
          say: (text) => out.enqueue(encoder.encode(text)),
          end: () => out.close(),
          signal: init.signal as AbortSignal,
        });
      },
    });
    return Promise.resolve(new Response(body));
  });
  return () => calls.filter((c) => c.path === "/api/activity/latest").length;
}

describe("the stream of changes", () => {
  let asked: () => number;
  beforeEach(() => {
    vi.useFakeTimers();
    streams = [];
    latest = 5;
    refused = false;
    trashAnswer = Promise.resolve("trash");
    reads = { task: 0, sessions: 0, presence: 0, counts: 0, questions: 0, settings: 0, trash: 0, proposal: 0 };
    asked = serve();
  });
  afterEach(() => {
    focusManager.setFocused(undefined);
    vi.useRealTimers();
  });

  async function open() {
    const page = renderApp(<Screen />);
    await wait(110); // no locks here: a tab looks once more at its mark first
    stream(0).say(RING);
    await wait(3_000);
    return page;
  }

  it("loads the page again at a ring, long before the interval", async () => {
    await open();
    const before = { ...reads };
    latest = 6;
    stream(0).say(RING);
    await wait(300);
    expect(reads.task).toBe(before.task + 1);
    // What every ring asks for is not asked again by the news it brought.
    expect(reads.sessions).toBe(before.sessions + 1);
    expect(reads.presence).toBe(before.presence + 1);
    expect(reads.counts).toBe(before.counts + 1);
  });

  it("asks at every ring what a proposal would change: that it no longer can may have no event", async () => {
    await open();
    const before = { ...reads };
    stream(0).say(RING);
    await wait(300);
    expect([reads.proposal, reads.task]).toEqual([before.proposal + 1, before.task]);
  });

  it("loads all of it again when the news came without its ring", async () => {
    await open();
    const before = { ...reads };
    latest = 6;
    for (let i = 0; i < 6; i++) {
      stream(0).say(": still here\n\n");
      await wait(LIVE_EVERY_MS);
    }
    await wait(300);
    expect(streams).toHaveLength(1);
    expect([reads.task, reads.sessions]).toEqual([before.task + 1, before.sessions + 1]);
  });

  it("loads what seldom changes at most every 30 seconds, and never leaves it behind", async () => {
    await open();
    const before = { ...reads };
    for (let second = 3; second < 90; second += 3) {
      latest += 1;
      stream(0).say(RING);
      await wait(3_000);
    }
    expect(reads.task).toBe(before.task + 29);
    expect(reads.settings - before.settings).toBeGreaterThanOrEqual(2);
    expect(reads.settings - before.settings).toBeLessThanOrEqual(3);
    // The last news is followed too, by all of it, and then nothing more is loaded.
    const quiet = async () => {
      stream(0).say(": still here\n\n");
      await wait(SELDOM_EVERY_MS + 1_000);
    };
    const news = { ...reads };
    latest += 1;
    stream(0).say(RING);
    await quiet();
    const after = { ...reads };
    expect(after.settings).toBeGreaterThan(news.settings);
    expect(after.trash).toBeGreaterThan(news.trash);
    await quiet();
    await quiet();
    expect([reads.settings, reads.trash]).toEqual([after.settings, after.trash]);
  });

  /** Somebody else's write, and its ring. */
  const news = () => {
    latest += 1;
    stream(0).say(RING);
  };
  const silence = async (ms: number) => {
    for (let left = ms; left > 0; left -= 15_000) {
      await wait(Math.min(left, 15_000));
      stream(0).say(": still here\n\n");
    }
  };

  it("loads what it left once, 30 seconds after the first news and as new as the last", async () => {
    await open(); // read 3 seconds ago
    const before = reads.settings;
    news();
    await silence(20_000);
    news();
    await silence(9_000);
    expect(reads.settings).toBe(before);
    await silence(2_000);
    expect(reads.settings).toBe(before + 1);
    await silence(120_000);
    expect(reads.settings).toBe(before + 1);
    // Read long ago: loaded with the news.
    news();
    await wait(300);
    expect(reads.settings).toBe(before + 2);
  });

  it("loads later what changed again after an own change loaded it", async () => {
    const { client } = await open();
    news();
    await wait(5_000);
    await act(() => invalidateAll(client));
    const before = reads.settings;
    news();
    await silence(60_000);
    expect(reads.settings).toBe(before + 1);
  });

  it("asks again when the news comes while the answer before it is on its way", async () => {
    const { client } = await open();
    trashAnswer = new Promise((done) => setTimeout(() => done("old"), 1_000));
    void invalidateAll(client);
    await wait(100);
    trashAnswer = Promise.resolve("new");
    news();
    await silence(60_000);
    expect(client.getQueryData(keys.trashCount)).toBe("new");
  });

  it("follows the news after the clock was set back", async () => {
    await open();
    const before = reads.settings;
    vi.setSystemTime(nowMs() - 3_600_000);
    news();
    await silence(60_000);
    expect(reads.settings).toBeGreaterThan(before);
  });

  it("does not load later what was loaded meanwhile", async () => {
    const { client } = await open();
    latest = 6;
    stream(0).say(RING);
    await wait(1_000);
    await act(() => invalidateAll(client));
    const before = { ...reads };
    stream(0).say(": still here\n\n");
    await wait(SELDOM_EVERY_MS + 1_000);
    expect(reads.settings).toBe(before.settings);
  });

  it("asks at a ring without an event for the agents' states, the waiting counts and the proposals only", async () => {
    await open();
    const before = { ...reads };
    stream(0).say(RING);
    await wait(300);
    expect(reads).toEqual({
      ...before,
      sessions: before.sessions + 1,
      presence: before.presence + 1,
      counts: before.counts + 1,
      proposal: before.proposal + 1,
    });
  });

  it("puts together a ring that comes in pieces, and takes no other line for one", async () => {
    await open();
    const before = asked();
    stream(0).say(": still here\n\nevent: cha");
    await wait(300);
    expect(asked()).toBe(before);
    stream(0).say("nged\ndata:\n\n");
    await wait(300);
    expect(asked()).toBe(before + 1);
  });

  it("asks rarely while it listens, and every few seconds while it cannot", async () => {
    await open();
    const listening = asked();
    await wait(LIVE_EVERY_MS * 2);
    expect(asked()).toBe(listening);
    refused = true;
    stream(0).end();
    await wait(100);
    await wait(LIVE_EVERY_MS * 2 + 100);
    expect(asked()).toBe(listening + 2);
    refused = false;
    await wait(30_000);
    expect(streams).toHaveLength(2);
  });

  it("opens a new stream when nothing was heard for long", async () => {
    await open();
    await wait(SILENCE_MS + 2_000);
    expect(streams).toHaveLength(2);
    expect(stream(0).signal.aborted).toBe(true);
  });

  it("listens to nothing in a hidden tab nor once the page is left", async () => {
    const page = await open();
    act(() => focusManager.setFocused(false));
    expect(stream(0).signal.aborted).toBe(true);
    await wait(60_000);
    expect(streams).toHaveLength(1);
    act(() => focusManager.setFocused(true));
    await wait(110);
    expect(streams).toHaveLength(2);
    page.unmount();
    expect(stream(1).signal.aborted).toBe(true);
  });

  it("opens no stream when other windows of the browser hold them all", async () => {
    const request = vi.fn((_name: string, _options: object, run: (lock: null) => Promise<void>) => run(null));
    vi.stubGlobal("navigator", { locks: { request } });
    renderApp(<Screen />);
    await wait(LIVE_EVERY_MS + 100);
    expect(request).toHaveBeenCalled();
    expect(streams).toHaveLength(0);
    expect(asked()).toBe(2);
  });

  it("listens while it holds a lock, and takes one that another window lets go", async () => {
    let free = false;
    let held = 0;
    const request = async (_name: string, _options: object, run: (lock: object | null) => Promise<void>) => {
      if (!free || held) return run(null);
      held += 1;
      await run({});
      held -= 1;
    };
    vi.stubGlobal("navigator", { locks: { request } });
    const page = renderApp(<Screen />);
    await wait(5_000);
    expect(streams).toHaveLength(0);
    free = true;
    await wait(35_000);
    expect([streams.length, held]).toEqual([1, 1]);
    page.unmount();
    await wait(10);
    expect(held).toBe(0);
  });

  describe("where the browser has no locks", () => {
    const place = (n: number) => `orylunex.changes.${n}`;
    beforeEach(() => vi.stubGlobal("navigator", {}));
    afterEach(() => localStorage.clear());

    it("keeps a mark while it listens, and takes it away after", async () => {
      const page = await open();
      const first = localStorage.getItem(place(0));
      expect(first).toBeTruthy();
      await wait(6_000);
      expect(localStorage.getItem(place(0))).not.toBe(first);
      page.unmount();
      await wait(10);
      expect(localStorage.getItem(place(0))).toBeNull();
    });

    it("takes its mark away when the page is loaded again", async () => {
      await open();
      window.dispatchEvent(new Event("pagehide"));
      expect(localStorage.getItem(place(0))).toBeNull();
    });

    it("lets go of a place that another window took while it slept", async () => {
      await open();
      const mine = stream(0);
      localStorage.setItem(place(0), `${nowMs()} other`);
      await wait(6_000);
      expect(mine.signal.aborted).toBe(true);
      expect(localStorage.getItem(place(0))).toMatch(/ other$/);
    });

    it("leaves a place to the window that took it at the same moment", async () => {
      renderApp(<Screen />);
      await wait(50);
      expect(localStorage.getItem(place(0))).toBeTruthy();
      localStorage.setItem(place(0), `${nowMs()} other`);
      await wait(200);
      expect(streams).toHaveLength(0);
      await wait(2_000);
      expect(streams).toHaveLength(1);
      expect(localStorage.getItem(place(1))).toBeTruthy();
    });

    it("opens no stream beside three others, until one is no longer renewed", async () => {
      for (const n of [0, 1, 2]) localStorage.setItem(place(n), `${nowMs()} other${n}`);
      renderApp(<Screen />);
      await wait(5_000);
      expect(streams).toHaveLength(0);
      await wait(45_000);
      expect(streams.length).toBeGreaterThan(0);
    });
  });
});
