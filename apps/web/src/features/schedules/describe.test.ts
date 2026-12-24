import { describe, expect, it } from "vitest";
import { setOrgPrefs } from "../../shared/lib/orgDate";
import { defaultRule, describeRule, hasTime, nextRunLabel, withKind, withTrigger } from "./describe";
import type { CronRule, PatternRule } from "./types";

setOrgPrefs({ timezone: "Asia/Ho_Chi_Minh", week_start: 0, working_days: [0, 1, 2, 3, 4] });

const weekly: PatternRule = {
  trigger: "fixed",
  kind: "rule",
  frequency: "weekly",
  interval: 2,
  weekdays: [0, 3],
  time: "08:00",
  timezone: "Asia/Ho_Chi_Minh",
  missed: "skip",
  starts_on: "2026-12-14",
  until: null,
  max_runs: null,
  span_days: 0,
};
const cron: CronRule = {
  trigger: "fixed",
  kind: "cron",
  expr: "0 9 * * mon-fri",
  timezone: "Europe/Berlin",
  missed: "stack",
  starts_on: "2026-12-14",
  until: null,
  max_runs: 5,
  span_days: 0,
};

describe("describeRule", () => {
  it("says how often, on which days, at what time", () => {
    expect(describeRule(weekly)).toBe("Every 2 weeks on Mon, Thu at 08:00");
    expect(describeRule({ ...weekly, interval: 1, weekdays: [], time: null })).toBe("Every week");
  });

  it("names a zone other than the org's, the end, and a cron expression", () => {
    expect(describeRule(cron)).toBe("Cron 0 9 * * mon-fri (Europe/Berlin) · 5 runs");
    expect(describeRule({ ...cron, max_runs: 1 })).toContain("· 1 run");
  });

  it("says what an after-completion rule counts from", () => {
    const after = withTrigger(weekly, "after_completion");
    expect(describeRule(after)).toBe("Every 2 weeks on Mon, Thu, after the last one is done");
    expect(describeRule({ ...after, basis: "completion" })).toContain("counted from the day the last one is done");
  });
});

describe("withTrigger and withKind", () => {
  it("drop the fields of the other trigger", () => {
    const after = withTrigger(weekly, "after_completion");
    expect(after).toMatchObject({ trigger: "after_completion", basis: "due" });
    expect(after).not.toHaveProperty("timezone");
    expect(after).not.toHaveProperty("time");
    expect(withTrigger(after, "fixed")).toMatchObject({ trigger: "fixed", time: "09:00", missed: "skip" });
  });

  it("turn a cron rule into a weekly pattern when it leaves the fixed trigger", () => {
    expect(withTrigger(cron, "after_completion")).toMatchObject({ kind: "rule", frequency: "weekly", interval: 1 });
  });

  it("switch a fixed rule between a pattern and a cron expression at its time", () => {
    expect(withKind(weekly, "cron")).toMatchObject({ kind: "cron", expr: "0 8 * * *", timezone: "Asia/Ho_Chi_Minh" });
    expect(withKind(cron, "rule")).toMatchObject({ kind: "rule", time: "09:00", weekdays: [] });
    expect(withKind(weekly, "rule")).toBe(weekly);
  });
});

describe("hasTime and defaultRule", () => {
  it("know which runs have a time of day", () => {
    expect(hasTime(cron)).toBe(true);
    expect(hasTime(weekly)).toBe(true);
    expect(hasTime({ ...weekly, time: null })).toBe(false);
  });

  it("start a new schedule weekly at 09:00 in the org's zone", () => {
    expect(defaultRule()).toMatchObject({
      trigger: "fixed",
      kind: "rule",
      frequency: "weekly",
      interval: 1,
      time: "09:00",
      timezone: "Asia/Ho_Chi_Minh",
      missed: "skip",
    });
  });
});

describe("nextRunLabel", () => {
  it("shows the next time in the schedule's zone, or in the browser's when the browser does not know it", () => {
    const next = { next_run_at: "2026-12-14T01:00:00+00:00", next_due: null };
    expect(nextRunLabel({ ...next, rule: weekly })).toContain("08:00");
    expect(() => nextRunLabel({ ...next, rule: { ...weekly, timezone: "Not/AZone" } })).not.toThrow();
  });
});
