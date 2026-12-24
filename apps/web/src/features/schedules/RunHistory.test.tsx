import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { fakeApi, renderApp } from "../../shared/test/render";
import { RunHistory } from "./RunHistory";
import type { Rule, RunRef } from "./types";

const rule: Rule = {
  trigger: "fixed",
  kind: "cron",
  expr: "0 9 * * *",
  timezone: "Asia/Ho_Chi_Minh",
  missed: "skip",
  starts_on: "2026-01-01",
  until: null,
  max_runs: null,
  span_days: 0,
};

const run = (runNo: number): RunRef => ({
  id: 100 + runNo,
  run_no: runNo,
  due: "2026-12-10",
  due_at: "2026-12-10T02:00:00+00:00",
  timezone: "Asia/Ho_Chi_Minh",
  status: "done",
  completed_at: null,
});

/** Runs `from` down to `to`, newest first. */
const runs = (from: number, to: number) => Array.from({ length: from - to + 1 }, (_, k) => run(from - k));

const schedule = (fields: Partial<Rule> = {}) => ({
  id: 4,
  rule: { ...rule, ...fields } as Rule,
  next_run_at: null,
  next_due: null,
});

describe("RunHistory", () => {
  it("loads the runs a page at a time and counts them all", async () => {
    const calls = fakeApi({
      "GET /api/schedules/4/runs": ({ search }) => {
        const offset = Number(search.get("offset") ?? 0);
        return { body: offset ? runs(70 - offset, 1) : runs(70, 21), total: 70 };
      },
    });
    renderApp(<RunHistory schedule={schedule()} />);
    expect(await screen.findByText("#70")).toBeTruthy();
    expect(screen.getByText("70")).toBeTruthy(); // the count of every run, not of those loaded
    expect(calls.filter((c) => c.path.endsWith("/runs"))).toHaveLength(1);
    for (let k = 0; k < 4; k++) fireEvent.click(screen.getByRole("button", { name: "Show 10 more" }));
    await waitFor(() => expect(calls.filter((c) => c.path.endsWith("/runs"))).toHaveLength(2));
    expect(calls.at(-1)?.search.get("offset")).toBe("50");
    expect(screen.queryByText("#20")).toBeNull();
    fireEvent.click(await screen.findByRole("button", { name: "Show 10 more" }));
    expect(await screen.findByText("#20")).toBeTruthy();
  });

  it("shows the runs when the browser does not know the schedule's time zone", async () => {
    fakeApi({ "GET /api/schedules/4/runs": () => ({ body: runs(3, 1), total: 3 }) });
    renderApp(<RunHistory schedule={schedule({ timezone: "Not/AZone" })} />);
    expect(await screen.findByText("#3")).toBeTruthy();
  });

  it("shows each run's time in the zone it was set in, whatever the schedule's is now", async () => {
    fakeApi({
      "GET /api/schedules/4/runs": () => [{ ...run(2), timezone: "America/New_York" }, run(1)],
    });
    renderApp(<RunHistory schedule={schedule({ timezone: "America/New_York" })} />);
    const rows = await screen.findAllByRole("listitem");
    expect(rows[0]?.textContent).toContain("Dec 9, 2026");
    expect(rows[1]?.textContent).toContain("Dec 10, 2026");
  });
});
