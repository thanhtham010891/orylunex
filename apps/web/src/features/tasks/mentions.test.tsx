import { act, renderHook, waitFor } from "@testing-library/react";
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import type { ReactNode } from "react";
import { describe, expect, it } from "vitest";
import { fakeApi } from "../../shared/test/render";
import { useMentionOptions } from "./mentions";
import { makeTask } from "./testing";

const wrapper = ({ children }: { children: ReactNode }) => (
  <QueryClientProvider client={new QueryClient({ defaultOptions: { queries: { retry: false } } })}>
    {children}
  </QueryClientProvider>
);

describe("useMentionOptions", () => {
  it("offers the task of the number, then those found, and only for the text typed now", async () => {
    fakeApi({
      "GET /api/tasks/1": () => ({ body: makeTask({ id: 1, title: "One" }) }),
      "GET /api/tasks/12": () => ({ body: makeTask({ id: 12, title: "Twelve" }) }),
      "GET /api/tasks": ({ search }) => ({
        body: search.get("q") === "1" ? [makeTask({ id: 1, title: "One" }), makeTask({ id: 31, title: "Plan 1" })] : [],
        total: undefined,
      }),
    });
    const { result } = renderHook(() => useMentionOptions(), { wrapper });
    act(() => result.current.onQuery("1"));
    await waitFor(() => expect(result.current.options.map((o) => o.id)).toEqual([1, 31]));

    act(() => result.current.onQuery("12"));
    expect(result.current.options).toEqual([]); // not task 1 while #12 is typed
    await waitFor(() => expect(result.current.options.map((o) => o.id)).toEqual([12]));

    act(() => result.current.onQuery(null));
    expect(result.current.options).toEqual([]);
  });

  it("offers the page of the number, and up to three pages of the project that have the word", async () => {
    const page = (id: number, title: string) => ({ id, title, project_id: 9, in_trash: id === 5 });
    fakeApi({
      "GET /api/tasks": () => ({ body: [makeTask({ id: 1, title: "Price list" })], total: undefined }),
      "GET /api/mentions/pages": ({ search }) => (search.get("id") === "4" ? [page(4, "Prices")] : [page(5, "Gone")]),
      "GET /api/projects/9/wiki/search": ({ search }) => ({
        body: search.get("q") === "pri" ? [6, 7, 8, 9].map((id) => page(id, `Price ${id}`)) : [],
        total: 4,
      }),
    });
    const { result } = renderHook(() => useMentionOptions(9), { wrapper });
    act(() => result.current.onQuery("pri"));
    await waitFor(() => expect(result.current.options.map((o) => o.id)).toEqual([1, 6, 7, 8]));
    expect(result.current.options.at(-1)?.detail).toBe("Wiki");
    act(() => result.current.onQuery("4"));
    await waitFor(() => expect(result.current.options.map((o) => o.id)).toEqual([4, 1]));
    act(() => result.current.onQuery("5")); // in the trash
    await waitFor(() => expect(result.current.options.map((o) => o.id)).toEqual([1]));
  });
});
