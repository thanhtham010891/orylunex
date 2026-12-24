import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fakeApi } from "../test/render";
import { request } from "./http";
import { keepSignInKey, onOtherTab, onSignedOut, signInKey } from "./signInKey";

const OUT = { status: 401, body: { detail: "Sign in to go on", code: "signed_out" } };

describe("the sign-in key", () => {
  beforeEach(() => keepSignInKey(null));
  afterEach(() => {
    keepSignInKey(null);
    vi.restoreAllMocks();
  });

  it("goes with every request once kept", async () => {
    const calls = fakeApi({ "GET /api/tasks": () => [] });
    await request("/api/tasks");
    keepSignInKey("k1");
    await request("/api/tasks");
    expect(calls.map((c) => c.headers["X-Orylunex-Key"])).toEqual([undefined, "k1"]);
  });

  it("tells once that the session is over, until the next sign-in", async () => {
    fakeApi({ "GET /api/tasks": () => OUT });
    const told = vi.fn();
    const stop = onSignedOut(told);
    keepSignInKey("k1");
    await expect(request("/api/tasks")).rejects.toThrow();
    await expect(request("/api/tasks")).rejects.toThrow();
    expect(told).toHaveBeenCalledTimes(1);
    keepSignInKey("k2");
    await expect(request("/api/tasks")).rejects.toThrow();
    expect(told).toHaveBeenCalledTimes(2);
    stop();
    keepSignInKey("k3");
    await expect(request("/api/tasks")).rejects.toThrow();
    expect(told).toHaveBeenCalledTimes(2);
  });

  it("does not take the late refusal of the old key for the end of the new session", async () => {
    fakeApi({
      "GET /api/tasks": () => {
        keepSignInKey("new");
        return OUT;
      },
    });
    const told = vi.fn();
    const stop = onSignedOut(told);
    keepSignInKey("old");
    await expect(request("/api/tasks")).rejects.toThrow();
    expect(told).not.toHaveBeenCalled();
    stop();
  });

  it("lasts as long as the page when the browser blocks storage", () => {
    vi.spyOn(Storage.prototype, "setItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    keepSignInKey("k1");
    expect(signInKey()).toBe("k1");
    vi.spyOn(Storage.prototype, "getItem").mockImplementation(() => {
      throw new Error("blocked");
    });
    expect(signInKey()).toBe("k1");
  });

  it("hears of another tab that signs in or out, not of its other settings", () => {
    const heard = vi.fn();
    const stop = onOtherTab(heard);
    window.dispatchEvent(new StorageEvent("storage", { key: "orylunex-theme" }));
    expect(heard).not.toHaveBeenCalled();
    window.dispatchEvent(new StorageEvent("storage", { key: "orylunex.key" }));
    window.dispatchEvent(new StorageEvent("storage", { key: null })); // everything cleared
    expect(heard).toHaveBeenCalledTimes(2);
    stop();
  });
});
