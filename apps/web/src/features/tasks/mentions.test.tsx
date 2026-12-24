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
});
