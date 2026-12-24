import { afterEach, describe, expect, it, vi } from "vitest";
import { daysUntil, formatBytes, formatDateTime, formatTime, INVALID_TAG, parseTags, plural } from "./format";
import { setOrgPrefs } from "./orgDate";

afterEach(() => vi.useRealTimers());

describe("parseTags", () => {
  it("trims, lowercases, removes duplicates and sorts, like the API", () => {
    expect(parseTags("b, A ,a,, c ")).toEqual(["a", "b", "c"]);
    expect(parseTags("")).toEqual([]);
    // An accent pasted as a letter and its mark is the same tag as one typed as one character.
    expect(parseTags(`${"Việc".normalize("NFD")}, việc`)).toEqual(["việc".normalize("NFC")]);
  });

  it("knows which tags the API refuses", () => {
    expect(INVALID_TAG.test("two words")).toBe(true);
    expect(INVALID_TAG.test("#web")).toBe(true);
    expect(INVALID_TAG.test("web-ui")).toBe(false);
  });
});

describe("formatBytes", () => {
  it("uses B, KB with one decimal below 10 KB, and MB", () => {
    expect(formatBytes(512)).toBe("512 B");
    expect(formatBytes(1536)).toBe("1.5 KB");
    expect(formatBytes(20 * 1024)).toBe("20 KB");
    expect(formatBytes(5 * 1024 * 1024)).toBe("5 MB");
    expect(formatBytes(1.25 * 1024 * 1024)).toBe("1.3 MB");
  });
});

describe("plural", () => {
  it("adds an s except for one", () => {
    expect(plural(1, "task")).toBe("1 task");
    expect(plural(0, "task")).toBe("0 tasks");
    expect(plural(2, "day")).toBe("2 days");
  });
});

describe("daysUntil", () => {
  it("counts from the org's today, not the browser's", () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    // 23:30 on Dec 12 in UTC is already Dec 13 in Ho Chi Minh City.
    vi.setSystemTime(new Date("2026-12-12T23:30:00Z"));
    setOrgPrefs({ timezone: "Asia/Ho_Chi_Minh", week_start: 0, working_days: [0, 1, 2, 3, 4] });
    expect(daysUntil("2026-12-13")).toBe(0);
    expect(daysUntil("2026-12-12")).toBe(-1);
    setOrgPrefs({ timezone: "UTC", week_start: 0, working_days: [0, 1, 2, 3, 4] });
    expect(daysUntil("2026-12-13")).toBe(1);
  });
});

describe("formatTime and formatDateTime", () => {
  it("show an instant in the time zone given, not the browser's", () => {
    const run = "2026-12-10T13:00:00+00:00"; // 08:00 in New York, 20:00 in Ho Chi Minh City
    expect(formatTime(run, "America/New_York")).toMatch(/0?8[:.]00/);
    expect(formatTime(run, "Asia/Ho_Chi_Minh")).toMatch(/20[:.]00|8[:.]00\s*PM/i);
    expect(formatDateTime(run, "America/New_York")).toContain("10");
    expect(formatDateTime("2026-12-10T03:00:00+00:00", "America/New_York")).toMatch(/Dec 9|9 Dec/);
  });

  it("fall back to the browser's zone for one the browser does not know", () => {
    // "Factory" is in Python's zone list but browsers refuse it: a page must still render.
    const run = "2026-12-10T13:00:00+00:00";
    expect(formatTime(run, "Factory")).toBe(formatTime(run));
    expect(formatDateTime(run, "Factory")).toBe(formatDateTime(run));
  });
});
