import { describe, expect, it } from "vitest";
import { addMonths, holidaysBetween, monthGrid, movedDates, parseMonth } from "./month";

describe("month", () => {
  it("reads the month of the URL, or falls back", () => {
    expect(parseMonth("2027-03", "2026-12")).toBe("2027-03");
    for (const bad of [null, "", "2027-13", "2027-3", "1999-12", "2101-01", "x"])
      expect(parseMonth(bad, "2026-12")).toBe("2026-12");
  });

  it("adds months across years", () => {
    expect(addMonths("2026-12", 1)).toBe("2027-01");
    expect(addMonths("2027-01", -1)).toBe("2026-12");
    expect(addMonths("2027-03", -15)).toBe("2025-12");
  });

  it("fills whole weeks that start on the org's first day of the week", () => {
    const feb = monthGrid("2027-02", 0); // 1 February 2027 is a Monday, the 28th a Sunday
    expect(feb).toHaveLength(28);
    expect(feb.every((d) => d.inMonth)).toBe(true);

    const march = monthGrid("2027-03", 6); // weeks from Sunday
    expect(march[0]).toEqual({ iso: "2027-02-28", day: 28, weekday: 6, inMonth: false });
    expect(march.at(-1)?.iso).toBe("2027-04-03");
    expect(march).toHaveLength(35);
    expect(monthGrid("2026-11", 0)).toHaveLength(42); // Sunday the 1st: six weeks
  });

  it("lists the holidays of the days shown, yearly ones on each year", () => {
    const holidays = [
      { date: "2000-01-01", name: "New Year", yearly: true },
      { date: "2024-02-29", name: "Leap day", yearly: true },
      { date: "2026-12-31", name: "Closed", yearly: false },
    ];
    expect([...holidaysBetween(holidays, "2026-12-28", "2027-01-03")]).toEqual([
      ["2027-01-01", "New Year"],
      ["2026-12-31", "Closed"],
    ]);
    expect(holidaysBetween(holidays, "2027-02-22", "2027-03-07").size).toBe(0);
    expect(holidaysBetween(holidays, "2028-02-28", "2028-03-01").get("2028-02-29")).toBe("Leap day");
  });

  it("moves the start date by as many days as the due date", () => {
    expect(movedDates({ start_date: "2027-03-01", due: "2027-03-03" }, "2027-03-10")).toEqual({
      start_date: "2027-03-08",
      due: "2027-03-10",
    });
    expect(movedDates({ start_date: null, due: "2027-03-03" }, "2027-02-27")).toEqual({
      start_date: null,
      due: "2027-02-27",
    });
  });
});
