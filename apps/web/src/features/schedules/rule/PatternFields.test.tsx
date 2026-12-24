import { fireEvent, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, describe, expect, it } from "vitest";
import { setOrgPrefs } from "../../../shared/lib/orgDate";
import { renderApp } from "../../../shared/test/render";
import type { PatternRule } from "../types";
import { PatternFields } from "./PatternFields";

const EVERY_DAY = [0, 1, 2, 3, 4, 5, 6];
const rule: PatternRule = {
  trigger: "fixed",
  kind: "rule",
  frequency: "daily",
  interval: 3,
  weekdays: [],
  starts_on: "2026-12-14",
  until: null,
  max_runs: null,
  span_days: 0,
};

const works = (working_days: number[]) => setOrgPrefs({ timezone: "UTC", week_start: 0, working_days });

/** The fields with their state; returns the latest rule. */
function show(initial: PatternRule): () => PatternRule {
  let latest = initial;
  function Form() {
    const [value, setValue] = useState(initial);
    latest = value;
    return <PatternFields value={value} onChange={setValue} />;
  }
  renderApp(<Form />);
  return () => latest;
}

const shortcut = () => screen.queryByRole("button", { name: "Every working day" });

describe("Every working day", () => {
  afterEach(() => works(EVERY_DAY));

  it("fills in every week on the org's working days, which can then be changed", () => {
    works([0, 1, 2, 3, 4, 5]);
    const latest = show(rule);
    fireEvent.click(screen.getByRole("button", { name: "Every working day" }));
    expect(latest()).toEqual({ ...rule, frequency: "weekly", interval: 1, weekdays: [0, 1, 2, 3, 4, 5] });
    expect(shortcut()).toHaveProperty("disabled", true);

    fireEvent.click(screen.getByRole("button", { name: "Sat" }));
    expect(latest().weekdays).toEqual([0, 1, 2, 3, 4]);
    expect(shortcut()).toHaveProperty("disabled", false);
  });

  it("leads to the settings while every day is a working day", () => {
    works(EVERY_DAY);
    show(rule);
    expect(shortcut()).toBeNull();
    expect(screen.getByRole("link", { name: "Working days are set in Settings" }).getAttribute("href")).toBe(
      "/settings",
    );
  });

  it("is not offered when the next run counts from the day the last one is done", () => {
    works([0, 1, 2, 3, 4]);
    show({ ...rule, trigger: "after_completion", basis: "completion" });
    expect(shortcut()).toBeNull();
  });
});
