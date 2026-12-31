/** Rendering components the way the app does (query client, router, toasts), over a fake API. */
import { QueryClient, QueryClientProvider } from "@tanstack/react-query";
import { render } from "@testing-library/react";
import type { ReactElement } from "react";
import { MemoryRouter, Route, Routes, useLocation } from "react-router";
import { vi } from "vitest";
import { ToastProvider } from "../ui/Toast";

/** One request the fake API received. */
export interface Call {
  method: string;
  path: string;
  search: URLSearchParams;
  body: unknown;
  headers: Record<string, string>;
}

/** Answer of a route: JSON body, optional status (200), total for list pages (`X-Total-Count`) and newest event of a
 * write (`X-Orylunex-Event`). */
export interface Reply {
  body?: unknown;
  status?: number;
  total?: number;
  event?: number;
}

/** A handler returns a Reply, or any other value as the JSON body, or a promise of one: an answer that takes time. */
export type Routes = Record<string, (call: Call) => unknown>;

/**
 * Replaces `fetch` with a fake API. Routes are keyed "METHOD /path" (no query string); a handler returns a Reply,
 * or any other value as the JSON body. Unknown routes answer 404. Returns the list of calls, in order.
 */
export function fakeApi(routes: Routes): Call[] {
  const calls: Call[] = [];
  const answer = (input: string, init: RequestInit = {}): Response | Promise<Response> => {
    const url = new URL(input, "http://test");
    const call: Call = {
      method: init.method ?? "GET",
      path: url.pathname,
      search: url.searchParams,
      body: typeof init.body === "string" ? JSON.parse(init.body) : undefined,
      headers: (init.headers ?? {}) as Record<string, string>,
    };
    calls.push(call);
    const handler = routes[`${call.method} ${call.path}`];
    if (!handler) return new Response(JSON.stringify({ detail: "Not found" }), { status: 404 });
    const out = handler(call);
    return out instanceof Promise ? out.then(replied) : replied(out);
  };
  const replied = (out: unknown): Response => {
    // A handler returns a Reply (body and/or status) or a bare body; the check tells them apart.
    const reply: Reply =
      out !== null && typeof out === "object" && ("body" in out || "status" in out) ? (out as Reply) : { body: out };
    const headers: Record<string, string> = { "Content-Type": "application/json" };
    if (reply.total !== undefined) headers["X-Total-Count"] = String(reply.total);
    if (reply.event !== undefined) headers["X-Orylunex-Event"] = String(reply.event);
    return new Response(reply.body === undefined ? null : JSON.stringify(reply.body), {
      status: reply.status ?? 200,
      headers,
    });
  };
  vi.stubGlobal("fetch", (input: string, init?: RequestInit) => Promise.resolve(answer(input, init)));
  return calls;
}

/** Shows where the app went after a navigation away from the route under test. */
function Landed() {
  return <p data-testid="landed">{useLocation().pathname}</p>;
}

/**
 * Renders `ui` inside the app's providers at `route`. `data` seeds the query cache: [query key, value] pairs.
 * With `path` (a route pattern such as "/tasks/:taskId"), `ui` is rendered as that route, so it can read its
 * parameters; any other location renders `landed`, which holds the path the app navigated to.
 */
export function renderApp(
  ui: ReactElement,
  { route = "/", data = [], path }: { route?: string; data?: [readonly unknown[], unknown][]; path?: string } = {},
) {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false, staleTime: Infinity } } });
  for (const [key, value] of data) client.setQueryData(key, value);
  const content = path ? (
    <Routes>
      <Route path={path} element={ui} />
      <Route path="*" element={<Landed />} />
    </Routes>
  ) : (
    ui
  );
  return {
    client,
    ...render(
      <QueryClientProvider client={client}>
        <MemoryRouter initialEntries={[route]}>
          <ToastProvider>{content}</ToastProvider>
        </MemoryRouter>
      </QueryClientProvider>,
    ),
  };
}

/**
 * Renders `useHook` (a mutation hook) inside the app's providers, with one cached query (`probeKey`), then runs
 * `act` on its result and waits for it to settle, whether it succeeds or fails. Returns the query client, so a test can
 * check what the mutation refreshed.
 */
export const probeKey = ["probe"] as const;
export async function runMutation<M>(useHook: () => M, act: (mutation: M) => Promise<unknown>) {
  let mutation: M | undefined;
  function Probe() {
    mutation = useHook();
    return null;
  }
  const { client } = renderApp(<Probe />, { data: [[probeKey, 1]] });
  if (mutation === undefined) throw new Error("the hook did not render");
  await act(mutation).catch(() => undefined);
  return client;
}
