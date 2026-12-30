import { formatDateTime } from "../../shared/lib/format";
import type { AgentSession } from "./api";
import { useAgentSessions } from "./api";

const DOES: Record<AgentSession["step"], string> = {
  lead: "Leading",
  work: "Working",
};

/** What one session does, in a few words: "Working for 12 min". `about`: the task, where the page does not say it. */
export function SessionText({ session, about = "" }: { session: AgentSession; about?: string }) {
  const does = `${DOES[session.step]}${about}`;
  if (session.state === "stuck")
    return <span className="font-semibold text-warning">{`${does}: stuck, needs you`}</span>;
  if (!session.heard)
    return (
      <span className="text-warning">
        {`${does}: not heard of since `}
        <time dateTime={session.seen_at}>{formatDateTime(session.seen_at)}</time>
      </span>
    );
  return <span className="text-success">{`${does} for ${session.minutes} min`}</span>;
}

/** Why a session is stuck, in the runner's words; null when it is not, or did not say. */
export const whyStuck = ({ state, doing }: AgentSession) =>
  state === "stuck" && doing?.state === "failed" && !doing.text.startsWith("$ ") ? doing.text : null;

/** Its newest step, or why it is stuck, on one line; none while it is not heard of: it would look under way. */
function Doing({ session }: { session: AgentSession }) {
  const { doing, heard } = session;
  if (!doing || !heard) return null;
  return (
    <span
      className={`block truncate text-[11px] text-muted ${whyStuck(session) ? "" : "font-mono"}`}
      title={doing.text}
    >
      {doing.text}
    </span>
  );
}

/** The line of a task an agent has: what its session does now; nothing without one. `step`: with its newest
 * step, where the page does not list them. */
export function TaskSessionLine({
  task,
  assignee,
  step = false,
  className = "",
}: {
  task: number;
  assignee: number;
  step?: boolean;
  className?: string;
}) {
  const [session] = useAgentSessions((s) => s.task_id === task && s.actor_id === assignee);
  if (!session) return null;
  return (
    <p className={`text-xs ${className}`}>
      <SessionText session={session} />
      {step ? <Doing session={session} /> : <span className="block text-fg-2 empty:hidden">{whyStuck(session)}</span>}
    </p>
  );
}

/** The sessions of an agent on the Activity page: in `project` when given. */
export function ActorSessions({ actor, name, project }: { actor: number; name: string; project?: number }) {
  const sessions = useAgentSessions((s) => s.actor_id === actor && (project === undefined || s.project_id === project));
  if (!sessions.length) return null;
  return (
    <ul className="mt-1 grid gap-0.5 text-xs" aria-label={`Sessions of ${name}`}>
      {sessions.map((s) => (
        <li key={`${s.project_id}-${s.task_id}`} className="min-w-0">
          <SessionText session={s} about={s.task_id === null ? "" : ` #${s.task_id}`} />
          <Doing session={s} />
        </li>
      ))}
    </ul>
  );
}
