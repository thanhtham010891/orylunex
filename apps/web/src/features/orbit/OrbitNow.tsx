import { type ReactNode, useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { describeError } from "../../shared/api/errors";
import { formatDateTime, formatTime, plural } from "../../shared/lib/format";
import { nowMs } from "../../shared/lib/orgDate";
import { scoped } from "../../shared/lib/projectParam";
import { useToast } from "../../shared/ui/Toast";
import { useNamedTasks } from "../tasks";
import { useOrbitCommand } from "./api";
import { Buttons } from "./Buttons";
import { Code } from "./Code";
import { Command } from "./Command";
import { Stopped } from "./Stopped";
import type { Decided, Orbit, OrbitCommand } from "./types";
import { left, type Look, textOf, wordsOf } from "./words";

const DOT: Record<Look, string> = {
  quiet: "bg-muted",
  good: "bg-success",
  busy: "bg-primary motion-safe:animate-pulse",
  held: "bg-warning",
  bad: "bg-danger",
};

/** What orbit does now, for everybody; and the buttons that start and stop it, for admins. */
export function OrbitNow({ project, orbit, admin }: { project: number; orbit: Orbit; admin: boolean }) {
  const toast = useToast();
  const command = useOrbitCommand(project);
  const press = (name: OrbitCommand, decided?: Decided) =>
    command.mutate({ name, decided }, { onError: (err) => toast(describeError(err), { type: "error" }) });
  const status = useRef<HTMLDivElement>(null);
  /** By a button that goes with what it does: the focus goes on from the state. */
  const pressGone = (name: OrbitCommand, decided?: Decided) => {
    status.current?.focus();
    press(name, decided);
  };
  if (!orbit.installed) return <NotInstalled admin={admin} />;
  if (orbit.away) return <Away orbit={orbit} admin={admin} />;

  const { look, title, more } = wordsOf(orbit);
  const busy = command.isPending;
  const stopped = orbit.doing === "off" && orbit.reason !== "";
  return (
    <>
      <div className="flex flex-wrap items-start justify-between gap-3 px-4 py-3.5">
        <div
          ref={status}
          role="status"
          tabIndex={-1}
          className="flex min-w-0 flex-1 basis-60 items-start gap-2.5 outline-none"
        >
          <span aria-hidden className={`mt-1.5 size-2.5 shrink-0 rounded-full ${DOT[look]}`} />
          <div className="min-w-0">
            <p className="font-semibold">{title}</p>
            {more && <p className="text-[13px] break-words text-fg-2">{more}</p>}
            {orbit.doing === "off" && orbit.at && (
              <p className="text-xs text-muted">
                Since {formatDateTime(orbit.at)}
                {!stopped && orbit.by && `, by ${orbit.by.name}`}
              </p>
            )}
            {stopped && admin && (
              <Link className="text-[13px] font-medium text-primary hover:underline" to="#log">
                See the log
              </Link>
            )}
          </div>
        </div>
        {admin && (
          <div className="ml-auto flex items-center gap-2">
            <Buttons orbit={orbit} busy={busy} press={press} />
          </div>
        )}
      </div>
      {orbit.doing === "stopping" && <TimeToCommit orbit={orbit} />}
      {orbit.doing === "off" && !stopped && admin && orbit.missing && <Missing project={project} orbit={orbit} />}
      {stopped && admin && <Stopped orbit={orbit} busy={busy} onStart={(decided) => pressGone("start", decided)} />}
      {orbit.asks > 0 && (
        <Remark
          action={
            admin && (
              <Link className="btn btn-sm" to={scoped("/waiting", project)}>
                Answer
              </Link>
            )
          }
        >
          {admin
            ? `Orbit asks you ${plural(orbit.asks, "question")}.`
            : `${plural(orbit.asks, "question")} of orbit ${orbit.asks === 1 ? "waits" : "wait"} for an admin.`}
        </Remark>
      )}
      <Remarks orbit={orbit} admin={admin} busy={busy} press={pressGone} />
      <Working orbit={orbit} />
      {orbit.code && (
        <Code
          code={orbit.code}
          fetch={
            admin &&
            (orbit.doing === "running" || orbit.doing === "waiting") && (
              <button type="button" className="btn btn-sm" disabled={busy} onClick={() => press("fetch")}>
                Fetch now
              </button>
            )
          }
        />
      )}
      {!admin && <Line>Only an admin starts and stops orbit.</Line>}
    </>
  );
}

const Line = ({ children }: { children: ReactNode }) => (
  <div className="border-t border-line px-4 py-3 text-[13px] text-muted">{children}</div>
);

function NotInstalled({ admin }: { admin: boolean }) {
  return (
    <div className="grid gap-2.5 px-4 py-3.5 text-[13px] text-fg-2">
      <p className="text-sm font-semibold text-fg">Orbit is not installed on the machine of Orylunex</p>
      {admin && (
        <>
          <p>Run this there once. Then a team of agents is started and stopped on this page.</p>
          <Command>orylunex service install --orbit</Command>
        </>
      )}
    </div>
  );
}

const AWAY = {
  away: ["The orbit service does not answer", "This says why:", "orylunex service status"],
  version: ["The orbit service is of another version", "Restart it:", "orylunex service restart"],
  database: ["The orbit service works with another database", "Restart it:", "orylunex service restart"],
} as const;

/** Nothing is known of the orbit then, so nothing old is shown as its state. */
function Away({ orbit, admin }: { orbit: Orbit; admin: boolean }) {
  const [title, todo, run] = AWAY[orbit.away || "away"];
  return (
    <div role="status" className="grid gap-2.5 px-4 py-3.5 text-[13px] text-fg-2">
      <p className="text-sm font-semibold text-fg">{title}</p>
      {admin && (
        <>
          <p>{todo}</p>
          <Command>{run}</Command>
        </>
      )}
    </div>
  );
}

function Missing({ project, orbit }: { project: number; orbit: Orbit }) {
  return (
    <Line>
      {orbit.missing === "pm" ? (
        <>
          Give an agent the role of PM in the{" "}
          <Link className="font-medium text-primary hover:underline" to={`/projects/${project}/edit`}>
            settings of the project
          </Link>
          .
        </>
      ) : (
        <>
          Write it under{" "}
          <Link className="font-medium text-primary hover:underline" to="#configuration">
            Configuration
          </Link>
          .
        </>
      )}
    </Line>
  );
}

function TimeToCommit({ orbit }: { orbit: Orbit }) {
  const [now, setNow] = useState(nowMs);
  useEffect(() => {
    const timer = setInterval(() => setNow(nowMs()), 500);
    return () => clearInterval(timer);
  }, []);
  const seconds = left(orbit.until, now);
  const count = orbit.sessions.length;
  return (
    <Line>
      {count && seconds
        ? `${plural(count, "session")} still ${count === 1 ? "commits its" : "commit their"} work: ${plural(seconds, "second")} left`
        : "Ending what still runs…"}
    </Line>
  );
}

interface RemarksProps {
  orbit: Orbit;
  admin: boolean;
  busy: boolean;
  press: (command: OrbitCommand) => void;
}

/** What somebody has to know while it is on. */
function Remarks({ orbit, admin, busy, press }: RemarksProps) {
  if (orbit.doing === "off" || orbit.doing === "stopping" || orbit.doing === "forcing") return null;
  const { since } = orbit.unread;
  const act = (text: string, command: OrbitCommand) =>
    admin && (
      <button type="button" className="btn btn-sm" disabled={busy} onClick={() => press(command)}>
        {text}
      </button>
    );
  return (
    <>
      {orbit.changed && (
        <Remark action={act("Restart", "restart")}>
          The configuration was changed since the start. It counts from the next start on.
        </Remark>
      )}
      {typeof since === "number" && (
        <Remark>
          New commits of the repository cannot be read since {formatTime(new Date(since * 1000).toISOString())}
          {admin && textOf(orbit.unread.why) && `: ${textOf(orbit.unread.why)}`}. The team goes on with what it has.
        </Remark>
      )}
      {orbit.silent && <Remark>The MCP server does not answer. The team goes on once it does.</Remark>}
      {orbit.paused && <Remark>The agents of this project are paused. Orbit goes on once they are resumed.</Remark>}
    </>
  );
}

const Remark = ({ children, action }: { children: ReactNode; action?: ReactNode }) => (
  <div className="flex flex-wrap items-center justify-between gap-2.5 border-t border-line bg-warning-soft px-4 py-2.5 text-[13px] text-warning">
    <p className="min-w-0 flex-1 basis-60 break-words">{children}</p>
    {action}
  </div>
);

/** Who works on what. */
function Working({ orbit: { doing, sessions } }: { orbit: Orbit }) {
  const named = useNamedTasks(sessions.map((s) => (s.task === null ? "" : `#${s.task}`)));
  if (doing !== "running" && doing !== "waiting" && doing !== "stopping") return null;
  if (!sessions.length) return doing !== "running" ? null : <Line>Nobody works right now.</Line>;
  return (
    <ul aria-label="Working now" className="border-t border-line">
      {sessions.map((s) => (
        <li
          key={`${s.agent} ${s.task}`}
          className="flex flex-wrap items-baseline gap-x-3 gap-y-0.5 border-b border-line px-4 py-2.5 text-[13px] last:border-b-0"
        >
          <span className="w-28 shrink-0 truncate font-medium">{s.agent}</span>
          <span className="min-w-0 flex-1 basis-48 break-words text-fg-2">
            {s.task === null ? "Leads the team" : named(s.task)}
          </span>
        </li>
      ))}
    </ul>
  );
}
