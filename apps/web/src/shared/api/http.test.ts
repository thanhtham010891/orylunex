import { afterEach, describe, expect, it, vi } from "vitest";
import { json, page, qs, READ_WITHIN_MS, request, send } from "./http";

describe("qs", () => {
  it("leaves out empty values and repeats a parameter for each item of a list", () => {
    expect(qs({ q: "", project: undefined, tag: ["bug", "mobile"], limit: 50 })).toBe("?tag=bug&tag=mobile&limit=50");
    expect(qs({ tag: [] })).toBe("");
  });
});

describe("request", () => {
  afterEach(() => {
    vi.unstubAllGlobals();
  });

  it("sends the header that lets the server serve a write without a JSON body from a browser with no Origin", async () => {
    const fetchMock = vi.fn().mockResolvedValue(new Response(null, { status: 204 }));
    vi.stubGlobal("fetch", fetchMock);
    await request("/api/tasks/1/attachments", { method: "POST", body: new FormData() });
    await request("/api/trash/1", { method: "DELETE" });
    for (const [, init] of fetchMock.mock.calls as [string, RequestInit][]) {
      expect(init.headers).toEqual({ "X-Requested-With": "orylunex" });
    }
  });

  it("says which field the server refused, and why", async () => {
    const detail = [{ loc: ["body", "due"], msg: "Input should be a valid date" }, { msg: "Too long" }, {}];
    vi.stubGlobal("fetch", vi.fn().mockResolvedValue(new Response(JSON.stringify({ detail }), { status: 422 })));
    await expect(request("/api/tasks")).rejects.toThrow("due: Input should be a valid date; Too long; Invalid value");
  });
});

describe("a server that does not answer", () => {
  afterEach(() => {
    vi.useRealTimers();
    vi.unstubAllGlobals();
  });

  /** Sends with `ask`, waits past the limit, and returns how it ended: null while it still waits. */
  async function wait(ask: () => Promise<unknown>) {
    vi.useFakeTimers();
    vi.stubGlobal(
      "fetch",
      (_url: string, init?: RequestInit) =>
        new Promise((_done, fail) => init?.signal?.addEventListener("abort", () => fail(init.signal?.reason as Error))),
    );
    let ended: unknown = null;
    ask().catch((error: unknown) => (ended = error));
    await vi.advanceTimersByTimeAsync(READ_WITHIN_MS - 1);
    expect(ended).toBeNull();
    await vi.advanceTimersByTimeAsync(2);
    return ended;
  }

  it("ends a read as a network error does", async () => {
    // What `fetch` rejects with when the server cannot be reached.
    expect(await wait(() => json("/api/tasks/1"))).toBeInstanceOf(TypeError);
    expect(await wait(() => page("/api/tasks", { signal: new AbortController().signal }))).toBeInstanceOf(TypeError);
  });

  it("leaves a write, which may have been saved, and a file, which may be large", async () => {
    expect(await wait(() => json("/api/tasks", send("POST", {})))).toBeNull();
    expect(await wait(() => request("/api/tasks/1/attachments/2/content"))).toBeNull();
  });
});
