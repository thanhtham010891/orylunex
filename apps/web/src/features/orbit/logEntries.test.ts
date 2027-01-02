import { describe, expect, it } from "vitest";
import { logEntries, sessionKeys } from "./logEntries";
import type { LogLine } from "./types";

const line = (place: number, who: string, text: string, more: Partial<LogLine> = {}): LogLine => ({
  place,
  at: 1_000 + place,
  who,
  text,
  task: null,
  then: "",
  bad: false,
  step: false,
  failed: false,
  how: "",
  ...more,
});
const shown = (lines: LogLine[]) =>
  logEntries(lines).map((e) =>
    e.kind === "line" ? e.line.text : `${e.who} ${e.task ?? ""}: ${e.lines.length}${e.end ? " ended" : ""}`,
  );

describe("logEntries", () => {
  it("puts the lines of each session together, also of two at once, the newest first", () => {
    const step = { step: true };
    expect(
      shown([
        line(1, "Me", "starts"),
        line(2, "", "the team of WEB"),
        line(3, "dev", "starts", { task: 1 }),
        line(4, "dev", "starts", { task: 2 }),
        line(5, "dev", "$ ls", { task: 1, ...step }),
        line(6, "dev", "Read a", { task: 2, ...step }),
        line(7, "dev", "ended: handed over", { task: 1 }),
        line(8, "Me", "stops it"),
        line(9, "dev", "starts", { task: 1 }),
        line(10, "dev", "$ ls", { task: 1, ...step }),
      ]),
    ).toEqual(["dev 1: 2", "stops it", "dev 2: 2", "dev 1: 3 ended", "the team of WEB", "starts"]);
  });

  it("keeps the key of a session while lines come and leave at both ends", () => {
    const step = (place: number) => line(place, "dev", "$ ls", { task: 1, step: true });
    const first = sessionKeys(logEntries([step(5), step(6)]), new Map());
    const more = sessionKeys(logEntries([step(3), step(5), step(6), step(7)]), first);
    const cut = sessionKeys(logEntries([step(7), step(8)]), more);
    expect([first.get(5), more.get(3), cut.get(7)]).toEqual([5, 5, 5]);
    expect(sessionKeys(logEntries([step(7), step(8)]), cut)).toBe(cut);
  });

  it("knows a session whose start is not read yet, and what went wrong in it", () => {
    const [session] = logEntries([
      line(5, "qa", "Read a", { task: 3, step: true }),
      line(6, "qa", "ended: it failed", { task: 3, bad: true }),
    ]);
    expect(session).toMatchObject({ kind: "session", who: "qa", task: 3, place: 5, bad: { place: 6 } });
  });
});
