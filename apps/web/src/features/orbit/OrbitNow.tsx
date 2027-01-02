import { PanelHead } from "../../shared/ui/PanelHead";
import { type ReactNode, useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { describeError } from "../../shared/api/errors";
import { formatTime, plural } from "../../shared/lib/format";
import { formatWhen } from "../../shared/lib/when";
import { nowMs } from "../../shared/lib/orgDate";
import { scoped } from "../../shared/lib/projectParam";
import { useToast } from "../../shared/ui/Toast";
import { LeftToPeople } from "../tasks";
import { useOrbitCommand } from "./api";
import { AtWork } from "./AtWork";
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
  if (!orbit.installed || orbit.away)
    return (
      <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
        {orbit.installed ? <Away orbit={orbit} admin={admin} /> : <NotInstalled admin={admin} />}
        <LeftToPeople project={project} />
      </div>
    );

  const { look, title, more } = wordsOf(orbit);
  const busy = command.isPending;
  const stopped = orbit.doing === "off" && orbit.reason !== "";
  const on = orbit.doing !== "off";
  return (
    <div className="grid grid-cols-[minmax(0,1fr)] gap-4">
      <section aria-labelledby="orbit-state" className="card overflow-hidden">
        <PanelHead id="orbit-state" icon="play" title="State" />
        <div className="flex flex-wrap items-center justify-between gap-3.5 px-4 py-4.5">
          <div
            ref={status}
            role="status"
            tabIndex={-1}
            className="flex min-w-0 flex-1 basis-60 items-center gap-3.5 outline-none"
          >
            <span aria-hidden className={`size-3 shrink-0 rounded-full ${DOT[look]}`} />
            <div className="min-w-0">
              <p className="text-lg leading-snug font-semibold tracking-tight">{title}</p>
              {more && <p className="text-[13px] break-words text-fg-2">{more}</p>}
              {orbit.at && orbit.wanted === on && (
                <p className="text-[13px] text-muted">
                  Since {formatWhen(orbit.at)}
                  {!stopped && orbit.by && `, ${on ? "started" : "stopped"} by ${orbit.by.name}`}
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
        {!admin && <Line>Only an admin starts and stops orbit.</Line>}
      </section>
      <LeftToPeople project={project} onGiven={() => status.current?.focus()} />
      <AtWork project={project} orbit={orbit} />
      {orbit.code && (
        <Code
          project={project}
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
    </div>
  );
}

const Line = ({ children }: { children: ReactNode }) => (
  <div className="border-t border-line px-4 py-3 text-[13px] text-muted">{children}</div>
);

const TODO = "grid gap-2.5 px-4 py-4 text-[13px] text-fg-2";

function NotInstalled({ admin }: { admin: boolean }) {
  return (
    <div className="card">
      <PanelHead icon="alert" title="Orbit is not installed on the machine of Orylunex" />
      {admin && (
        <div className={TODO}>
          <p>Run this there once. Then a team of agents is started and stopped on this page.</p>
          <Command>orylunex service install --orbit</Command>
        </div>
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
    <div role="status" className="card">
      <PanelHead icon="alert" title={title} />
      {admin && (
        <div className={TODO}>
          <p>{todo}</p>
          <Command>{run}</Command>
        </div>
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
