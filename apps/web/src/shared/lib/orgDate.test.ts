import { describe, expect, it } from "vitest";
import { browserTimeZone, dateIn, orgTimeZone, orgWeekStart, setOrgPrefs, timeIn, timeZoneOptions } from "./orgDate";

const at = new Date("2026-12-12T23:30:00Z");

describe("org dates", () => {
  it("read the date and time of an instant in a zone", () => {
    expect(dateIn("UTC", at)).toBe("2026-12-12");
    expect(dateIn("Asia/Ho_Chi_Minh", at)).toBe("2026-12-13");
    expect(dateIn("America/New_York", at)).toBe("2026-12-12");
    expect(timeIn("Asia/Ho_Chi_Minh", at)).toBe("06:30");
    expect(timeIn("UTC", new Date("2026-12-12T00:05:00Z"))).toBe("00:05");
  });

  it("use the browser's zone for one the browser does not know", () => {
    expect(dateIn("Factory", at)).toBe(dateIn(browserTimeZone(), at));
    expect(timeIn("Factory", at)).toBe(timeIn(browserTimeZone(), at));
    setOrgPrefs({ timezone: "Factory", week_start: 0, working_days: [0, 1, 2, 3, 4, 5, 6] });
    expect(orgTimeZone()).toBe(browserTimeZone());
  });

  it("use the org's zone and week start once they are set", () => {
    setOrgPrefs({ timezone: "Europe/Berlin", week_start: 6, working_days: [0, 1, 2, 3, 4] });
    expect(orgTimeZone()).toBe("Europe/Berlin");
    expect(orgWeekStart()).toBe(6);
  });

  it("offer every zone with the current one, sorted", () => {
    const zones = timeZoneOptions("Antarctica/Troll");
    expect(zones).toContain("Antarctica/Troll");
    expect([...zones].sort()).toEqual(zones);
    expect(new Set(zones).size).toBe(zones.length);
  });
});
