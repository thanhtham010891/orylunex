import { useQuery } from "@tanstack/react-query";
import { act, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { makeSettings } from "../features/settings/testing";
import { keys } from "../shared/api/keys";
import { LIVE_EVERY_MS } from "../shared/api/liveUpdates";
import { fakeApi, renderApp } from "../shared/test/render";
import { Layout } from "./Layout";

function open(confirmed: boolean) {
  const news = { id: 5 };
  fakeApi({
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
  return { news, read };
}

describe("Layout", () => {
  afterEach(() => vi.useRealTimers());

  it("follows what is recorded, whatever the page", async () => {
    vi.useFakeTimers();
    vi.stubGlobal("scrollTo", vi.fn());
    const { news, read } = open(true);
    // Off the interval's beat, so that each answer has come when it is looked for.
    await act(() => vi.advanceTimersByTimeAsync(LIVE_EVERY_MS + 100));
    expect(read).toHaveBeenCalledOnce();
    news.id = 6;
    await act(() => vi.advanceTimersByTimeAsync(LIVE_EVERY_MS));
    expect(read).toHaveBeenCalledTimes(2);
  });

  it("offers to set the time zone on Home until the settings are saved once", async () => {
    vi.stubGlobal("scrollTo", vi.fn());
    open(false);
    expect(await screen.findByText(/^Dates follow/)).toBeTruthy();
  });
});
