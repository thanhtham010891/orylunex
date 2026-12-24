import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { act, renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { describe, expect, it, vi } from "vitest";
import { fakeApi } from "../../shared/test/render";
import { useSetTaskStatus, useTaskPages } from "./api";
import { makeTask } from "./testing";
import type { Task } from "./types";

/** A list of `count` tasks, with `loaded` of them on screen. `asked()` is what was asked for since: "offset+limit". */
async function listOf(count: number, loaded: number) {
  const server = { tasks: Array.from({ length: count }, (_, i) => makeTask({ id: i + 1 })), fail: 0 };
  const calls = fakeApi({
    "GET /api/tasks": ({ search }) => {
      const from = Number(search.get("offset") ?? 0);
      if (from > 0 && server.fail > 0) {
        server.fail -= 1;
        return { status: 500, body: {} };
      }
      const body = server.tasks.slice(from, from + Number(search.get("limit")));
      return { body, total: from ? undefined : server.tasks.length };
    },
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: 1, retryDelay: 0 } } });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  const { result } = renderHook(() => useTaskPages({ sort: "due" }), { wrapper });
  const shows = (n: number) => waitFor(() => expect(result.current.tasks).toHaveLength(n));
  await shows(Math.min(50, count));
  for (let n = 100; n <= loaded; n += 50) {
    act(() => result.current.more());
    await shows(n);
  }
  calls.length = 0;
  return {
    server,
    result,
    shows,
    asked: () => calls.map((c) => `${c.search.get("offset") ?? 0}+${c.search.get("limit")}`),
    refresh: () => act(() => client.invalidateQueries()),
  };
}

describe("a task whose status changes", () => {
  it("shows as the server returned it before the list is fetched again, and in its place after", async () => {
    let list = [makeTask({ id: 1 }), makeTask({ id: 2 })];
    let arrive = () => undefined as void;
    fakeApi({ "GET /api/tasks": () => ({ body: list, total: 2 }) });
    const lists = fetch;
    vi.stubGlobal("fetch", async (path: string, init?: RequestInit) => {
      if (init?.method === "PATCH") {
        list = [makeTask({ id: 2 }), makeTask({ id: 1, status: "done", version: 2 })];
        return Response.json(list[1]);
      }
      if (list[0]?.id === 2) await new Promise<void>((done) => (arrive = done));
      return lists(path, init);
    });
    const client = new QueryClient();
    const wrapper = ({ children }: { children: ReactNode }) => (
      <QueryClientProvider client={client}>{children}</QueryClientProvider>
    );
    const { result } = renderHook(() => ({ list: useTaskPages({}), set: useSetTaskStatus() }), { wrapper });
    const shown = () => result.current.list.tasks.map((t) => `${t.id} ${t.status}`);
    await waitFor(() => expect(shown()).toEqual(["1 open", "2 open"]));
    act(() => result.current.set.mutate({ id: 1, version: 1, change: { status: "done" } }));
    await waitFor(() => expect(shown()).toEqual(["1 done", "2 open"]));
    act(() => arrive());
    await waitFor(() => expect(shown()).toEqual(["2 open", "1 done"]));
  });
});

describe("a list fetched again", () => {
  it("asks once for one page, and once for four", async () => {
    const one = await listOf(300, 50);
    await one.refresh();
    expect(one.asked()).toEqual(["0+50"]);

    const four = await listOf(300, 200);
    four.server.tasks = four.server.tasks.map((t): Task => (t.id === 180 ? { ...t, title: "Changed", version: 2 } : t));
    const before = four.result.current.tasks;
    await four.refresh();
    expect(four.asked()).toEqual(["0+200"]);
    await waitFor(() => expect(four.result.current.tasks.find((t) => t.id === 180)?.title).toBe("Changed"));
    expect(four.result.current.total).toBe(300);
    // The others are the same objects: their rows are not drawn again.
    expect(four.result.current.tasks.filter((t, i) => t !== before[i])).toHaveLength(1);
  });

  it("asks for each further 200", async () => {
    const { refresh, asked, result } = await listOf(300, 250);
    await refresh();
    expect(asked()).toEqual(["0+200", "200+50"]);
    expect(result.current.tasks.map((t) => t.id)).toEqual(Array.from({ length: 250 }, (_, i) => i + 1));
  });

  it("loads one page on Show more, also after a refresh", async () => {
    const { refresh, asked, result, shows } = await listOf(300, 100);
    await refresh();
    act(() => result.current.more());
    await shows(150);
    expect(asked()).toEqual(["0+100", "100+50"]);
    await refresh();
    expect(asked().at(-1)).toBe("0+150");
  });

  it("shows a list that got shorter", async () => {
    const { server, refresh, asked, result, shows } = await listOf(300, 200);
    server.tasks = server.tasks.slice(0, 70);
    await refresh();
    await shows(70);
    expect(asked()).toEqual(["0+200"]);
    expect([result.current.tasks.length, result.current.total, result.current.hasMore]).toEqual([70, 70, false]);
  });

  it("goes on from the part that failed", async () => {
    const { server, refresh, asked, result } = await listOf(300, 250);
    server.fail = 1;
    await refresh();
    expect(asked()).toEqual(["0+200", "200+50", "200+50"]);
    expect(result.current.tasks).toHaveLength(250);
  });

  it("keeps nothing of a refresh that another one replaced", async () => {
    const { server, refresh, result, shows } = await listOf(300, 200);
    const first = refresh();
    server.tasks = server.tasks.slice(10);
    await Promise.all([first, refresh()]);
    await shows(200);
    expect(result.current.tasks[0]?.id).toBe(11);
    expect(result.current.total).toBe(290);
  });
});
