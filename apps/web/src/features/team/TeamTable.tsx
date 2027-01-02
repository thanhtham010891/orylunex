import { scoped } from "../../shared/lib/projectParam";
import { Link } from "react-router";
import { formatDateTime } from "../../shared/lib/format";
import { taskAnchor } from "../history";
import { blockingError } from "../../shared/api/refresh";
import { QueryError, SkeletonList } from "../../shared/ui/Feedback";
import { usePerson } from "../account";
import { ActorSessions } from "../sessions";
import { usePresence, useTeam } from "./api";
import type { AgentPresence, TeamMember } from "./types";

type Activity = NonNullable<TeamMember["last_activity"]>;

/** An agent's state, in words; "Not seen" in the warning colour when work waits for it. */
const STATE: Record<AgentPresence["state"], string> = { working: "Working", waiting: "Waiting", not_seen: "Not seen" };
const STATE_TONE: Record<AgentPresence["state"], string> = {
  working: "text-success",
  waiting: "text-fg-2",
  not_seen: "text-muted",
};

/** What an actor did last, in a few words. */
const DID: Record<Activity["type"], string> = {
  created: "Created",
  updated: "Changed",
  trashed: "Trashed",
  restored: "Restored",
  dependency_added: "Linked",
  dependency_removed: "Unlinked",
  attachment_added: "Attached a file to",
  attachment_deleted: "Removed a file from",
  commented: "Commented on",
  asked: "Asked about",
  answered: "Answered about",
  moved: "Moved",
  confirmed: "Confirmed",
  confirmation_removed: "Unconfirmed",
};

/**
 * Every actor, one card each: its tasks in progress, its counts
 * and what it did last. `selected` is the actor whose activity is shown: its card's button is pressed, and pressing it
 * again shows everyone's. With `project`, its work in that project (or in Home) only.
 */
export function TeamTable({
  project,
  selected,
  onSelect,
}: {
  project?: number | "none";
  selected?: number;
  onSelect: (actor?: number) => void;
}) {
  const team = useTeam(project);
  const presence = usePresence(project);
  const me = usePerson();
  // States that can no longer be read are not shown: a runner that stopped would look alive.
  const states = new Map((presence.unread ? [] : (presence.data ?? [])).map((p) => [p.actor_id, p]));
  if (team.isLoading) return <SkeletonList count={2} />;
  if (blockingError(team.error, team.data)) return <QueryError error={team.error} what="The team" />;
  const members = team.data ?? [];
  return (
    <>
      {presence.unread && (
        <p role="status" className="mb-3 text-xs text-warning">
          The agents&apos; states could not be read.
        </p>
      )}
      <ul className="grid grid-cols-[minmax(0,1fr)] gap-3 sm:grid-cols-2">
        {members.map((m) => (
          <MemberCard
            key={m.actor.id}
            member={m}
            presence={states.get(m.actor.id)}
            you={m.actor.id === me?.id}
            project={project}
            selected={m.actor.id === selected}
            onSelect={() => onSelect(m.actor.id === selected ? undefined : m.actor.id)}
          />
        ))}
      </ul>
      {members.every((m) => m.actor.kind === "human") && (
        <p className="mt-3 text-xs text-muted">
          <span className="font-semibold text-fg-2">No agent yet.</span>{" "}
          {me?.access === "member" ? (
            "An admin adds them."
          ) : (
            <>
              Add one in{" "}
              <Link to="/settings/agents" className="text-primary hover:underline">
                Settings → Agents
              </Link>
              , which shows how it connects.
            </>
          )}
        </p>
      )}
    </>
  );
}

function MemberCard({
  member,
  presence,
  you,
  project,
  selected,
  onSelect,
}: {
  member: TeamMember;
  /** An agent's state; none for a person. */
  presence?: AgentPresence;
  /** Whether it is the card of the signed-in person. */
  you: boolean;
  project?: number | "none";
  selected: boolean;
  onSelect: () => void;
}) {
  const { actor, working_on, in_progress, unfinished, done_today, waiting_questions, last_activity } = member;
  const nameId = `member-${actor.id}`;
  return (
    <li className={`card px-4 py-3.5 ${selected ? "ring-2 ring-primary" : ""}`} aria-labelledby={nameId}>
      <div className="flex items-baseline justify-between gap-2">
        <h3 id={nameId} className="truncate text-[14px] font-semibold">
          {actor.name}{" "}
          <span className="ml-1 text-xs font-normal text-muted">
            {you ? "you" : actor.kind === "human" ? "person" : "agent"}
          </span>
        </h3>
        <button
          type="button"
          className="btn btn-ghost h-7 px-2 text-xs"
          aria-label={`Show activity of ${actor.name}`}
          aria-pressed={selected}
          onClick={onSelect}
        >
          Show activity
        </button>
      </div>

      {presence && <PresenceLine presence={presence} />}
      {actor.kind === "agent" && (
        <ActorSessions actor={actor.id} name={actor.name} project={typeof project === "number" ? project : undefined} />
      )}

      <dl className="mt-2 flex flex-wrap gap-x-4 gap-y-1 text-xs text-fg-2">
        <Count label="In progress" value={in_progress} />
        <Count label="Unfinished" value={unfinished} />
        <Count label="Done today" value={done_today} />
        {waiting_questions > 0 && (
          <div className="flex gap-1">
            <dt>Questions</dt>
            <dd>
              <Link to={scoped("/waiting", project ?? "none")} className="font-semibold text-primary tabular-nums">
                {waiting_questions} waiting
              </Link>
            </dd>
          </div>
        )}
      </dl>

      {working_on.length > 0 && (
        <ul className="mt-2 grid grid-cols-[minmax(0,1fr)] gap-0.5 text-[13px]" aria-label={`${actor.name} works on`}>
          {working_on.map((t) => (
            <li key={t.id} className="truncate">
              <Link to={`/tasks/${t.id}`} className="hover:text-primary">
                <span className="text-muted">#{t.id}</span> {t.title}
              </Link>
            </li>
          ))}
          {in_progress > working_on.length && (
            <li className="text-xs text-muted">and {in_progress - working_on.length} more in progress</li>
          )}
        </ul>
      )}

      <p className="mt-2 truncate text-xs text-muted">
        {last_activity ? (
          <>
            {DID[last_activity.type]}{" "}
            <Link
              to={`/tasks/${last_activity.task.id}#${taskAnchor(last_activity.type)}`}
              className="text-fg-2 hover:text-primary"
            >
              #{last_activity.task.id} {last_activity.task.title}
            </Link>
            , <time dateTime={last_activity.created_at}>{formatDateTime(last_activity.created_at)}</time>
          </>
        ) : (
          "Nothing done yet"
        )}
      </p>
    </li>
  );
}

function PresenceLine({ presence }: { presence: AgentPresence }) {
  const { state, seen_at, seen_minutes, has_work } = presence;
  const warn = state === "not_seen" && has_work;
  return (
    <p className="mt-1 text-xs">
      <span className="sr-only">State: </span>
      <span className={`font-semibold ${warn ? "text-warning" : STATE_TONE[state]}`}>{STATE[state]}</span>
      {warn && <span className="sr-only">, work waits for it</span>}
      {seen_minutes !== null && (
        <span className="text-muted">
          {" · "}
          <time dateTime={seen_at ?? undefined}>Seen {seen_minutes} min ago</time>
        </span>
      )}
    </p>
  );
}

function Count({ label, value }: { label: string; value: number }) {
  return (
    <div className="flex gap-1">
      <dt>{label}</dt>
      <dd className="font-semibold text-fg tabular-nums">{value}</dd>
    </div>
  );
}
