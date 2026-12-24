import { describe, expect, it } from "vitest";
import { retentionError, settingsChanges, settingsValues } from "./settingsFormValues";
import { makeSettings } from "./testing";

describe("settings form values", () => {
  it("check the trash retention", () => {
    const values = settingsValues(makeSettings());
    expect(retentionError(values)).toBe("");
    for (const retention of ["6", "91", "7.5", ""]) {
      expect(retentionError({ ...values, retention })).toBe("Between 7 and 90 days.");
    }
  });

  it("send only what changed", () => {
    const base = makeSettings();
    const values = { ...settingsValues(base), retention: "60", workingDays: [0, 1, 2, 3, 4, 5] };
    expect(settingsChanges(values, base)).toEqual({ trash_retention_days: 60, working_days: [0, 1, 2, 3, 4, 5] });
  });

  it("send nothing for unchanged confirmed settings, and the time zone to confirm new ones", () => {
    expect(settingsChanges(settingsValues(makeSettings()), makeSettings())).toBeNull();
    const fresh = makeSettings({ confirmed: false, timezone: "UTC" });
    expect(settingsChanges(settingsValues(fresh), fresh)).toEqual({ timezone: "UTC" });
  });
});
