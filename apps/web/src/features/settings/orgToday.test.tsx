import { act, screen } from "@testing-library/react";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { setOrgPrefs } from "../../shared/lib/orgDate";
import { fakeApi, renderApp } from "../../shared/test/render";
import { useOrgToday } from "./api";
import { makeSettings } from "./testing";

const START = new Date("2026-12-16T12:00:00Z");

const Today = () => <p>{useOrgToday().today}</p>;

beforeEach(() => {
  setOrgPrefs({ timezone: "", week_start: 0, working_days: [0] });
  vi.useFakeTimers();
  vi.setSystemTime(START);
});
afterEach(() => vi.useRealTimers());

// One is before the browser's midnight wherever the tests run, the other after it.
it.each([
  ["Pacific/Kiritimati", "2026-12-17T10:00:00Z", "2026-12-18"],
  ["Pacific/Pago_Pago", "2026-12-17T11:00:00Z", "2026-12-17"],
])("changes at midnight in %s, when the settings come after the page", async (timezone, midnight, day) => {
  fakeApi({ "GET /api/settings": () => makeSettings({ timezone }) });
  renderApp(<Today />);
  await act(() => vi.advanceTimersByTimeAsync(1_000));
  await act(() => vi.advanceTimersByTimeAsync(new Date(midnight).getTime() - START.getTime() - 61_000));
  expect(screen.queryByText(day)).toBeNull();
  await act(() => vi.advanceTimersByTimeAsync(3 * 60_000));
  expect(screen.getByText(day)).toBeTruthy();
});
