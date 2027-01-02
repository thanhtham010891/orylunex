import { Avatar } from "../../shared/ui/Avatar";
import { useAgentSessions } from "../sessions";
import { useActors, useNamedTasks } from "../tasks";
import type { Orbit } from "./types";
import { usageOf } from "./words";

/** Who works on what, since when and with which step; and how much of the Claude account is used. */
export function AtWork({ project, orbit }: { project: number; orbit: Orbit }) {
  const { doing, sessions } = orbit;
  const named = useNamedTasks(sessions.map((s) => (s.task === null ? "" : `#${s.task}`)));
  const told = useAgentSessions((s) => s.project_id === project && s.heard);
  const { data: actors } = useActors();
  if (doing !== "running" && doing !== "waiting" && doing !== "stopping") return null;
  const usage = usageOf(orbit);
  return (
    <div
      className={`grid grid-cols-[minmax(0,1fr)] items-start gap-4 ${usage.length ? "md:grid-cols-[minmax(0,1.5fr)_minmax(0,1fr)]" : ""}`}
    >
      <section aria-labelledby="at-work" className="card px-5 py-4 max-sm:px-4">
        <h2 id="at-work" className="text-sm font-semibold">
          At work now
        </h2>
        {!sessions.length && <p className="mt-2 text-[13px] text-muted">Nobody works right now.</p>}
        <ul aria-label="Working now" className="divide-y divide-line">
          {sessions.map(({ agent, task }) => {
            const id = actors?.find((a) => a.name === agent)?.id;
            const more = told.find((t) => t.actor_id === id && t.task_id === task);
            return (
              <li key={`${agent} ${task}`} className="flex gap-3 py-2.5 last:pb-0">
                <Avatar name={agent} />
                <div className="min-w-0 flex-1 text-sm">
                  <p>
                    <b className="font-semibold">{agent}</b>
                    {more && <span className="ml-1.5 text-[13px] text-muted">{more.minutes} min</span>}
                  </p>
                  <p className="break-words text-fg-2">{task === null ? "Leads the team" : named(task)}</p>
                  {more?.doing && (
                    <p className="truncate font-mono text-xs text-muted" title={more.doing.text}>
                      {more.doing.text}
                    </p>
                  )}
                </div>
              </li>
            );
          })}
        </ul>
      </section>
      {usage.length > 0 && (
        <section aria-labelledby="account" className="card px-5 py-4 max-sm:px-4">
          <h2 id="account" className="mb-2 text-sm font-semibold">
            Claude account
          </h2>
          <ul className="grid gap-3 text-sm">
            {usage.map(({ name, used, until }) => (
              <li key={name}>
                <p className="flex justify-between gap-3">
                  {name}
                  <span className="text-[13px] text-muted">
                    {used}%{until && `, until ${until}`}
                  </span>
                </p>
                <span aria-hidden className="mt-1.5 block h-1.5 overflow-hidden rounded-full bg-surface-3">
                  <span
                    className={`block h-full rounded-full ${used >= 90 ? "bg-warning" : "bg-fg-2"}`}
                    style={{ width: `${Math.min(used, 100)}%` }}
                  />
                </span>
              </li>
            ))}
          </ul>
        </section>
      )}
    </div>
  );
}
