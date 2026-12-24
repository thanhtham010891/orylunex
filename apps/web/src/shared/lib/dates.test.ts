import { describe, expect, it } from "vitest";
import { dayNumber, fromDayNumber, quickDates, weekday } from "./dates";

describe("dayNumber and fromDayNumber", () => {
  it("count days from 1970-01-01, whatever the time zone", () => {
    expect(dayNumber("1970-01-01")).toBe(0);
    expect(dayNumber("1970-01-02")).toBe(1);
    expect(dayNumber("2027-01-01") - dayNumber("2026-12-31")).toBe(1);
  });

  it("go back and forth, across a leap day and a DST change", () => {
    for (const iso of ["2028-02-28", "2028-02-29", "2028-03-01", "2026-03-29", "2026-10-25", "2099-12-31"])
      expect(fromDayNumber(dayNumber(iso))).toBe(iso);
    expect(dayNumber("2028-03-01") - dayNumber("2028-02-28")).toBe(2);
  });
});

describe("weekday", () => {
  it("counts from Monday", () => {
    expect(weekday("2026-12-14")).toBe(0);
    expect(weekday("2026-12-20")).toBe(6);
    expect(weekday("1970-01-01")).toBe(3);
  });
});

describe("quickDates", () => {
  const dates = (today: string, weekStart: number) => quickDates(today, weekStart).map((d) => `${d.label} ${d.date}`);

  it("offers today, tomorrow and the first day of next week", () => {
    // Wednesday 2026-12-16.
    expect(dates("2026-12-16", 0)).toEqual(["Today 2026-12-16", "Tomorrow 2026-12-17", "Next week 2026-12-21"]);
    expect(dates("2026-12-16", 6)).toEqual(["Today 2026-12-16", "Tomorrow 2026-12-17", "Next week 2026-12-20"]);
  });

  it("goes a whole week ahead on the first day of a week, across a year", () => {
    expect(dates("2026-12-28", 0).at(-1)).toBe("Next week 2027-01-04");
  });

  it("leaves next week out when it is tomorrow", () => {
    expect(dates("2026-12-20", 0)).toEqual(["Today 2026-12-20", "Tomorrow 2026-12-21"]);
  });
});
