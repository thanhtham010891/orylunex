import { focusManager, useInfiniteQuery, useMutation, useQuery } from "@tanstack/react-query";
import { act, fireEvent, screen } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fakeApi, renderApp } from "../test/render";
import { events, json, send } from "./http";
import { keys, useInvalidateAll } from "./keys";
import { LIVE_EVERY_MS, useLiveUpdates } from "./liveUpdates";

let latest: number | "down";
/** How often each query on screen was read. */
let reads: Record<string, number>;
/** Ends the change, or the next page, on its way. */
let finish: () => void;

const read = (name: string) => () => {
  reads[name] = (reads[name] ?? 0) + 1;
  return Promise.resolve(name);
};
const later = () => new Promise<string>((done) => (finish = () => done("late")));

function Screen() {
  useLiveUpdates();
  useQuery({ queryKey: keys.task(1), queryFn: read("task") });
  useQuery({ queryKey: keys.stats(), queryFn: read("stats") });
  useQuery({ queryKey: keys.attachmentContent(1, 2), queryFn: read("image") });
  useQuery({ queryKey: keys.activity({}), queryFn: read("activity") });
  useQuery({ queryKey: keys.timeline(), queryFn: read("timeline of all") });
  useQuery({ queryKey: keys.timeline(3), queryFn: read("timeline of one") });
  const pages = useInfiniteQuery({
    queryKey: keys.taskPages({}),
    queryFn: ({ pageParam }) => (pageParam ? later() : read("list")()),
    initialPageParam: 0,
    getNextPageParam: () => 1,
  });
  const change = useMutation({ mutationFn: later });
  const save = useMutation({
    mutationFn: () => json("/api/tasks/1", send("PATCH", {})),
    onSettled: useInvalidateAll(),
  });
  return (
    <>
      <p draggable>Card</p>
      <button onClick={() => void pages.fetchNextPage()}>Show more</button>
      <button onClick={() => change.mutate()}>Change</button>
      <button onClick={() => save.mutate()}>Save</button>
      <p>{pages.data?.pages.length} pages</p>
    </>
  );
}

const wait = (ms: number) => act(() => vi.advanceTimersByTimeAsync(ms));

describe("useLiveUpdates", () => {
  let asked: () => number;
  beforeEach(async () => {
    vi.useFakeTimers();
    latest = 5;
    events.loaded = 0;
    reads = {};
    const calls = fakeApi({
      "GET /api/activity/latest": () => (latest === "down" ? { status: 400, body: { detail: "No" } } : { id: latest }),
      "PATCH /api/tasks/1": () => ({ body: {}, event: (latest = 6) }),
    });
    asked = () => calls.filter((c) => c.path === "/api/activity/latest").length;
    renderApp(<Screen />);
    await wait(100);
    expect(reads).toEqual({
      task: 1,
      stats: 1,
      image: 1,
      activity: 1,
      "timeline of all": 1,
      "timeline of one": 1,
      list: 1,
    });
  });
  afterEach(() => {
    focusManager.setFocused(undefined);
    vi.useRealTimers();
  });

  it("loads what is on screen again once something was recorded, and only then", async () => {
    await wait(LIVE_EVERY_MS);
    expect([asked(), reads.task]).toEqual([2, 1]);
    latest = 6;
    await wait(LIVE_EVERY_MS);
    // Not the bytes of an image, which never change, the activity, which adds its news, nor the largest read of all.
    expect(reads).toEqual({
      task: 2,
      stats: 2,
      image: 1,
      activity: 1,
      "timeline of all": 1,
      "timeline of one": 2,
      list: 2,
    });
    await wait(LIVE_EVERY_MS);
    expect(reads.task).toBe(2);
  });

  it("waits until a dragged card is let go, also when its drop takes it away", async () => {
    for (const [i, end] of ["dragEnd", "drop"].entries()) {
      fireEvent.dragStart(screen.getByText("Card"));
      latest = 6 + i;
      await wait(LIVE_EVERY_MS * 2);
      expect(reads.task).toBe(1 + i);
      fireEvent[end as "drop"](screen.getByText("Card"));
      await wait(500);
      expect(reads.task).toBe(2 + i);
    }
  });

  it("waits until a change on its way is done", async () => {
    fireEvent.click(screen.getByText("Change"));
    latest = 6;
    await wait(LIVE_EVERY_MS);
    expect(reads.task).toBe(1);
    finish();
    await wait(500);
    expect(reads.task).toBe(2);
  });

  it("loads its own change once, and what others changed after it", async () => {
    fireEvent.click(screen.getByText("Save"));
    await wait(LIVE_EVERY_MS * 2);
    expect(reads).toMatchObject({ task: 2, list: 2, activity: 2 });
    latest = 7;
    await wait(LIVE_EVERY_MS);
    expect(reads.task).toBe(3);
  });

  it("loads again what somebody else changed while its own change was on its way", async () => {
    fireEvent.click(screen.getByText("Save"));
    await wait(100);
    latest = 7; // written just after the answer
    await wait(LIVE_EVERY_MS);
    expect(reads.task).toBe(3);
  });

  it("does not cancel a Show more", async () => {
    fireEvent.click(screen.getByText("Show more"));
    latest = 6;
    await wait(LIVE_EVERY_MS);
    expect(reads.list).toBe(1);
    finish();
    await wait(100);
    expect(screen.getByText("2 pages")).toBeTruthy();
    await wait(500);
    expect(reads.list).toBe(2);
  });

  it("asks nothing in a hidden tab, and once when it is shown again", async () => {
    focusManager.setFocused(false);
    latest = 6;
    await wait(LIVE_EVERY_MS * 3);
    expect([asked(), reads.task]).toEqual([1, 1]);
    focusManager.setFocused(true);
    await wait(LIVE_EVERY_MS);
    expect([asked(), reads.task]).toEqual([2, 2]);
  });

  it("misses nothing when an ask fails", async () => {
    latest = "down";
    await wait(LIVE_EVERY_MS);
    expect([asked(), reads.task]).toEqual([2, 1]);
    latest = 6;
    await wait(LIVE_EVERY_MS);
    expect(reads.task).toBe(2);
  });
});
