import { formatDateTime } from "../../shared/lib/format";
import type { LogLine, LogRun } from "./types";

// Made once: for thousands of lines, `toLocaleTimeString` takes half a second. Marked as pure: otherwise the bundler
// puts this file into the first visit.
const CLOCK = /* @__PURE__ */ new Intl.DateTimeFormat(undefined, { timeStyle: "medium", hour12: false });
const DAY = /* @__PURE__ */ new Intl.DateTimeFormat(undefined, { dateStyle: "medium" });
export const iso = (seconds: number) => new Date(seconds * 1000).toISOString();
export const clock = (seconds: number) => CLOCK.format(seconds * 1000);
const day = (seconds: number) => DAY.format(seconds * 1000);
export const nameOf = (run: LogRun) => `${formatDateTime(iso(run.at))}, ${run.by ? `by ${run.by}` : "by itself"}`;

/** The day a line is of, where it is another one than that of the line before, or of the start of the run. */
export const newDay = (lines: LogLine[], index: number, run: LogRun) => {
  const [before, now] = [day(lines[index - 1]?.at ?? run.at), day(lines[index]?.at ?? run.at)];
  return now === before ? "" : now;
};

export function asText(run: LogRun, lines: LogLine[]): string {
  const texts = lines.flatMap(({ at, who, task, text, then, bad, failed, how }, index) => [
    ...[newDay(lines, index, run)].filter(Boolean),
    [
      clock(at),
      who || "orbit",
      typeof task === "number" ? `#${task}` : "",
      `${bad ? "Error: " : ""}${text}`,
      failed && `(did not work${how && `: ${how}`})`,
      then && `(${then})`,
    ]
      .filter(Boolean)
      .join("  ")
      .replaceAll("\n", "\n    "),
  ]);
  return [`Orbit, ${nameOf(run)}`, ...texts].join("\n");
}
