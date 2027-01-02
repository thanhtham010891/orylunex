import { formatTime } from "../../shared/lib/format";
import { formatWhen } from "../../shared/lib/when";
import { nowMs } from "../../shared/lib/orgDate";
import type { Orbit } from "./types";

/** How the state looks: at rest, at work, on its way, held up, or stopped by an error. */
export type Look = "quiet" | "good" | "busy" | "held" | "bad";

export interface Words {
  look: Look;
  title: string;
  /** What is said below it, if anything. */
  more?: string;
}

const STEPS: Record<string, string> = {
  begin: "Preparing the start",
  project: "Reading the project",
  login: "Checking the login of Claude Code",
  copy: "Reading the repository",
  "first-copy": "Copying the repository for the first time, which can take some minutes",
  sandbox: "Trying the sandbox, which takes about a minute",
};

/** Why it stopped by itself: what everybody reads, and what an admin can do. `said`: the words of orbit itself tell
 * an admin more, such as which folder. */
interface Reason {
  title: string;
  todo: string;
  said?: boolean;
}

const START_AGAIN = "then start again.";
const DISK: Reason = { title: "The disk is full", todo: `Make room, ${START_AGAIN}` };
const REASONS: Record<string, Reason> = {
  disk: DISK,
  restored: { title: "Off since a backup was restored", todo: "Start again when you are ready." },
  configuration: { title: "The configuration is not right", todo: `Correct it under Configuration, ${START_AGAIN}` },
  pm: {
    title: "The project has no PM agent",
    todo: `Give an agent the role of PM in the settings of the project, ${START_AGAIN}`,
  },
  login: {
    title: "Claude Code is not logged in",
    todo: `Log in with claude /login on the machine of Orylunex, with the claude_config_dir of the configuration if it names one, ${START_AGAIN}`,
  },
  key: {
    title: "Claude Code used an API key instead of the subscription",
    todo: `Take the key out of the settings of Claude Code or of your shell, ${START_AGAIN}`,
  },
  server: {
    title: "The MCP server does not answer",
    todo: `orylunex service status says whether it runs. Start it, ${START_AGAIN}`,
  },
  locked: {
    title: "Another orbit works for this project",
    todo: `Perhaps one of an older Orylunex, in a terminal: stop it there with Ctrl-C, ${START_AGAIN}`,
  },
  copy: {
    title: "The repository cannot be read",
    todo: `Correct that, or the configuration, ${START_AGAIN}`,
    said: true,
  },
  base: {
    title: "The base branch is not in the repository",
    todo: `Correct base_branch under Configuration, or make the branch, ${START_AGAIN}`,
    said: true,
  },
  behind: { title: "The named repository lacks code", todo: `Bring it over, ${START_AGAIN}`, said: true },
  unsupported: { title: "Orbit cannot work with this repository", todo: "", said: true },
  folder: { title: "The repository is not the one of before", todo: "" },
  branches: { title: "Work of the team is missing in its copy of the repository", todo: "" },
  programs: { title: "A program is missing or too old", todo: `Correct that, ${START_AGAIN}`, said: true },
  sandbox: { title: "The sandbox does not hold", todo: `Correct that, ${START_AGAIN}`, said: true },
  folders: { title: "The folders of Orylunex changed", todo: "Start again.", said: true },
  token: { title: "Orylunex refused the PM agent", todo: "Start again." },
  state: { title: "What the team remembers cannot be read", todo: "", said: true },
};
const UNKNOWN: Reason = { title: "Orbit ended by itself several times", todo: "Start again.", said: true };

const EMPTY: Reason = {
  title: "The repository has no commit yet",
  todo: "Then start again. Or delete the line repository under Configuration, and orbit makes a repository itself.",
  said: true,
};

const reasonOf = (code: string): Reason => REASONS[code] ?? UNKNOWN;

/** Why one stopped. */
export const whyOf = ({ reason, about }: Pick<Orbit, "reason" | "about">): Reason =>
  reason === "base" && about.reason === "empty"
    ? EMPTY
    : reason === "copy" && about.reason === "disk"
      ? DISK
      : reasonOf(reason);

/** `text` of what orbit sent, or nothing when it is no text. */
export const textOf = (value: unknown): string => (typeof value === "string" ? value : "");

const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);
const at = (seconds: number) => formatTime(new Date(seconds * 1000).toISOString());

/** The rest of the time to commit, in seconds. */
export const left = (until: number | null, now: number): number =>
  until === null ? 0 : Math.max(0, Math.ceil(until - now / 1000));

function starting({ step, waits, until }: Orbit): string {
  if (!waits) return `${STEPS[step] ?? STEPS.begin}…`;
  const why = waits === "claude" ? "Claude does not answer" : capital(waits);
  return until === null ? why : `${why}. Tried again at ${at(until)}`;
}

/** The usage of the Claude account, as far as it is known: of a window that is over, nothing is. */
export function usageOf({ usage }: Orbit): { name: string; used: number; until: string }[] {
  const parts = [
    ["5 hours", usage.five_hour],
    ["Week", usage.seven_day],
  ] as const;
  return parts.flatMap(([name, w]) =>
    typeof w?.used === "number" && !(w.until !== null && w.until * 1000 <= nowMs())
      ? [
          {
            name,
            used: Math.round(w.used),
            until: w.until === null ? "" : formatWhen(new Date(w.until * 1000).toISOString()),
          },
        ]
      : [],
  );
}

/** The state in words, the same for everybody. */
export function wordsOf(orbit: Orbit): Words {
  switch (orbit.doing) {
    case "starting":
      return { look: "busy", title: "Starting", more: starting(orbit) };
    case "running":
      return { look: "good", title: "Working" };
    case "waiting":
      return {
        look: "held",
        title: "Waiting",
        more: capital(orbit.waits),
      };
    case "restarting":
      return {
        look: "held",
        title: "Starts again by itself",
        more: `${reasonOfRestart(orbit.waits)}${orbit.until === null ? "" : `. Next try at ${at(orbit.until)}`}`,
      };
    case "stopping":
      return { look: "busy", title: "Stopping", more: orbit.wanted ? "It starts again after that." : undefined };
    case "forcing":
      return { look: "busy", title: "Force stopping", more: "Ending everything it started…" };
    case "off":
      if (orbit.reason) return { look: "bad", title: "Stopped", more: whyOf(orbit).title };
      return orbit.missing
        ? {
            look: "quiet",
            title: "Not set up",
            more: orbit.missing === "pm" ? "The project has no PM agent." : "Nobody wrote its configuration yet.",
          }
        : { look: "quiet", title: "Off" };
  }
}

const reasonOfRestart = (code: string) => (code in REASONS ? reasonOf(code).title : "It ended by itself");

const PLAIN = /^[\w@%+=:,./-]+$/;
/** A path as an argument of a command in a terminal. */
export const quoted = (path: string): string => (PLAIN.test(path) ? path : `'${path.replaceAll("'", `'\\''`)}'`);
