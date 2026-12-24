import { describe, expect, it } from "vitest";
import type { Rule } from "../types";
import { clamp } from "./clamp";
import { ruleError } from "./ruleError";

const rule: Rule = {
  trigger: "fixed",
  kind: "rule",
  frequency: "daily",
  interval: 1,
  weekdays: [],
  time: null,
  timezone: "UTC",
  missed: "skip",
  starts_on: "2026-12-14",
  until: null,
  max_runs: null,
  span_days: 0,
};

describe("ruleError", () => {
  it("accepts a complete rule", () => {
    expect(ruleError(rule)).toBeUndefined();
  });

  it("points at what the API would refuse", () => {
    expect(ruleError({ ...rule, starts_on: "" })).toMatch(/first run/);
    expect(ruleError({ ...rule, until: "" })).toMatch(/last date/);
    expect(ruleError({ ...rule, until: "2026-12-13" })).toMatch(/on or after the first run/);
    expect(ruleError({ ...rule, until: "2026-12-14" })).toBeUndefined();
    expect(ruleError({ ...rule, timezone: "" })).toMatch(/time zone/);
    const { frequency: _f, interval: _i, weekdays: _w, time: _t, ...common } = rule;
    expect(ruleError({ ...common, kind: "cron", trigger: "fixed", expr: "0 9 * *" })).toMatch(/five fields/);
    expect(ruleError({ ...common, kind: "cron", trigger: "fixed", expr: " 0 9 * * mon " })).toBeUndefined();
  });
});

describe("clamp", () => {
  it("keeps a typed number within its bounds, and anything else at the minimum", () => {
    expect(clamp("5", 10)).toBe(5);
    expect(clamp("50", 10)).toBe(10);
    expect(clamp("-3", 10)).toBe(1);
    expect(clamp("", 10)).toBe(1);
    expect(clamp("abc", 10, 0)).toBe(0);
  });
});
