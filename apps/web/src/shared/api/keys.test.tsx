import { QueryClient, QueryClientProvider, QueryObserver } from "@tanstack/react-query";
import { renderHook } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it } from "vitest";
import { keys, useInvalidateAll } from "./keys";

/** A query on screen whose next fetch waits for `release`. */
function mounted(client: QueryClient, queryKey: readonly unknown[]) {
  let release = () => undefined as void;
  let fetches = 0;
  const observer = new QueryObserver(client, {
    queryKey,
    queryFn: () => {
      fetches += 1;
      return fetches === 1 ? Promise.resolve(fetches) : new Promise<number>((done) => (release = () => done(fetches)));
    },
  });
  const stop = observer.subscribe(() => undefined);
  return { release: () => release(), fetches: () => fetches, stop };
}

describe("useInvalidateAll", () => {
  it("refetches everything, but waits only for what carries versions, not for counts", async () => {
    const client = new QueryClient();
    const task = mounted(client, keys.task(1));
    const stats = mounted(client, keys.stats());
    const history = mounted(client, keys.history(1));
    await client.refetchQueries();
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    );
    const { result } = renderHook(() => useInvalidateAll(), { wrapper });

    let done = false;
    const waiting = result.current().then(() => (done = true));
    await Promise.resolve();
    expect([task.fetches(), stats.fetches(), history.fetches()]).toEqual([2, 2, 2]);

    // The counts are still loading: the change is done once the task is back.
    task.release();
    await waiting;
    expect(done).toBe(true);
    stats.release();
    history.release();
    for (const q of [task, stats, history]) q.stop();
  });

  it("starts the lists of tasks first, and the counts last: a browser sends only some requests at a time", async () => {
    const client = new QueryClient();
    const started: string[] = [];
    const stops = [keys.stats(), keys.history(1), keys.project(1), keys.taskPages({}), keys.task(1)].map((queryKey) =>
      new QueryObserver(client, {
        queryKey,
        queryFn: () => {
          started.push(String(queryKey[0]));
          return 1;
        },
      }).subscribe(() => undefined),
    );
    await client.refetchQueries();
    started.length = 0;
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    );
    const { result } = renderHook(() => useInvalidateAll(), { wrapper });
    await result.current();
    expect(started).toEqual(["task-pages", "project", "task", "stats", "history"]);
    for (const stop of stops) stop();
  });

  it.each([
    ["the bytes of an attachment, which no change alters", keys.attachmentContent(1, 2)],
    ["the newest event, which would load the page a second time at once", keys.latestEvent],
  ])("leaves %s", async (_, queryKey) => {
    const client = new QueryClient();
    const left = mounted(client, queryKey);
    await client.refetchQueries();
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    );
    const { result } = renderHook(() => useInvalidateAll(), { wrapper });
    await result.current();
    expect(left.fetches()).toBe(1);
    left.stop();
  });
});
