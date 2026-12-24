import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { renderHook, waitFor } from "@testing-library/react";
import type { ReactNode } from "react";
import { expect, vi } from "vitest";

/**
 * Renders the query of `use("a")`, then of `use("b")`, against a server that never answers, and checks that the first
 * request was cancelled once nobody waited for it, and the second was not.
 */
export async function expectCancelledOnChange(use: (key: "a" | "b") => unknown) {
  const sent: (AbortSignal | null | undefined)[] = [];
  vi.stubGlobal("fetch", (_url: string, init?: RequestInit) => {
    sent.push(init?.signal);
    return new Promise(() => undefined);
  });
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } });
  const wrapper = ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  );
  const { rerender } = renderHook(({ key }) => use(key), { wrapper, initialProps: { key: "a" as "a" | "b" } });
  await waitFor(() => expect(sent).toHaveLength(1));
  rerender({ key: "b" });
  await waitFor(() => expect(sent).toHaveLength(2));
  expect([sent[0]?.aborted, sent[1]?.aborted]).toEqual([true, false]);
}
