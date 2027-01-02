import { focusManager, useQuery } from "@tanstack/react-query";
import { act, fireEvent, screen } from "@testing-library/react";
import { useLayoutEffect } from "react";
import { Link, Route, Routes, useOutletContext } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { makeSettings } from "../features/settings/testing";
import { keys } from "../shared/api/keys";
import { LIVE_EVERY_MS } from "../shared/api/liveUpdates";
import { fakeApi, renderApp } from "../shared/test/render";
import { Layout } from "./Layout";

function open(confirmed: boolean) {
  const news = { id: 5 };
  const calls = fakeApi({
    "GET /api/settings": () => makeSettings({ confirmed }),
    "GET /api/projects": () => [],
    "GET /api/questions/counts": () => [],
    "GET /api/activity/latest": () => ({ ...news }),
  });
  const read = vi.fn(() => Promise.resolve("a task"));
  function Shown() {
    useQuery({ queryKey: keys.task(1), queryFn: read });
    return null;
  }
  renderApp(
    <>
      <Layout />
      <Shown />
    </>,
  );
  return { news, read, asked: (path: string) => calls.filter((c) => c.path === path).length };
}

/** Noon in UTC: the same day in the zone of the machine and in the one of the settings, or all is read again once they
 * are loaded, as on a new day. */
const NOON = new Date("2026-12-15T12:00:00Z");

describe("Layout", () => {
  afterEach(() => vi.useRealTimers());

  it("follows what is recorded, whatever the page", async () => {
    vi.useFakeTimers({ now: NOON });
    vi.stubGlobal("scrollTo", vi.fn());
    const { news, read } = open(true);
    // Off the interval's beat, so that each answer has come when it is looked for.
    await act(() => vi.advanceTimersByTimeAsync(LIVE_EVERY_MS + 100));
    expect(read).toHaveBeenCalledOnce();
    news.id = 6;
    await act(() => vi.advanceTimersByTimeAsync(LIVE_EVERY_MS));
    expect(read).toHaveBeenCalledTimes(2);
  });

  it("goes on asking how much waits in a hidden tab, and nothing else", async () => {
    vi.useFakeTimers({ now: NOON });
    vi.stubGlobal("scrollTo", vi.fn());
    const { asked } = open(true);
    await act(() => vi.advanceTimersByTimeAsync(1000));
    const before = [asked("/api/questions/counts"), asked("/api/activity/latest")];
    act(() => focusManager.setFocused(false));
    await act(() => vi.advanceTimersByTimeAsync(30_000));
    act(() => focusManager.setFocused(undefined));
    expect([asked("/api/questions/counts"), asked("/api/activity/latest")]).toEqual([(before[0] ?? 0) + 1, before[1]]);
  });

  it("offers to set the time zone on Home until the settings are saved once", async () => {
    vi.stubGlobal("scrollTo", vi.fn());
    open(false);
    expect(await screen.findByText(/^Dates follow/)).toBeTruthy();
  });

  it("folds the sidebar beside a page with a column of its own, unless it is opened there", async () => {
    vi.stubGlobal("scrollTo", vi.fn());
    fakeApi({ "GET /api/settings": () => makeSettings(), "GET /api/projects": () => [] });
    function Wide() {
      const makeRoom = useOutletContext<(classes: string) => void>();
      useLayoutEffect(() => {
        makeRoom("room");
        return () => makeRoom("");
      }, [makeRoom]);
      return <Link to="/other">Leave</Link>;
    }
    renderApp(
      <Routes>
        <Route element={<Layout />}>
          <Route index element={<Wide />} />
          <Route path="other" element={<Link to="/">Back</Link>} />
        </Route>
      </Routes>,
    );
    const press = (name: string) => fireEvent.click(screen.getByRole("button", { name }));
    fireEvent.click(await screen.findByText("Leave"));
    await screen.findByRole("button", { name: "Collapse sidebar" });
    expect(screen.getByRole("main").className).not.toContain("room");
    fireEvent.click(screen.getByText("Back"));
    press("Expand sidebar");
    expect(screen.getByRole("main").className).toContain("room");
    press("Collapse sidebar");
    press("Expand sidebar");
    fireEvent.click(screen.getByText("Leave"));
    press("Collapse sidebar"); // the choice for the other pages
    fireEvent.click(screen.getByText("Back"));
    press("Expand sidebar"); // folded again on the way in
    fireEvent.click(screen.getByText("Leave"));
    expect(screen.getByRole("button", { name: "Expand sidebar" })).toBeTruthy();
    localStorage.clear();
  });
});
