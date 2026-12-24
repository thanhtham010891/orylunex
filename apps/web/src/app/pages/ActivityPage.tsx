import { useSearchParams } from "react-router";
import { filesOf } from "../../features/attachments";
import { ACTIVITY_KINDS, ActivityFeed, type ActivityKind } from "../../features/history";
import { KindFilter, TeamTable } from "../../features/team";
import { useLatestEvent } from "../../shared/api/liveUpdates";
import { Breadcrumbs, Section } from "../../shared/ui/Feedback";
import { useScope } from "./scope";

/** A positive id from the address, or none. */
const idParam = (value: string | null) => (value && /^[1-9]\d*$/.test(value) ? Number(value) : undefined);

/** A kind of event from the address, or none (everything). */
const kindParam = (value: string | null) => ACTIVITY_KINDS.find((k) => k === value);

/** The work and the activity of a project, or of Home: a card per actor beside what they did. */
export function ActivityPage() {
  const { project, crumbs } = useScope("Activity");
  const latest = useLatestEvent();
  const [params, setParams] = useSearchParams();
  const actor = idParam(params.get("actor"));
  const kind = kindParam(params.get("kind"));

  function show(name: "actor" | "kind", value: number | ActivityKind | undefined) {
    setParams(
      (current) => {
        const next = new URLSearchParams(current);
        if (value === undefined) next.delete(name);
        else next.set(name, String(value));
        return next;
      },
      { replace: true },
    );
  }

  return (
    <>
      {/* The breadcrumbs say it already: the heading is for a screen reader. */}
      <h1 className="sr-only">Activity</h1>
      <Breadcrumbs items={crumbs} />
      {/* The people beside the activity on a wide screen; above it on a narrow one. */}
      <div className="grid items-start gap-6 lg:grid-cols-[minmax(0,1fr)_340px]">
        <div className="min-w-0 lg:order-last">
          <h2 className="sr-only">People and agents</h2>
          <TeamTable project={project} selected={actor} onSelect={(id) => show("actor", id)} />
        </div>
        {/* Not clipped: the icons of the activity sit on the border of the card. */}
        <div className="min-w-0 [&>section]:overflow-visible">
          <Section
            id="team-activity"
            icon="rotate"
            title="Activity"
            actions={<KindFilter kind={kind} onChange={(k) => show("kind", k)} />}
            bodyClassName="px-4 py-3"
          >
            <ActivityFeed filters={{ actor, project, kind }} latest={latest} filesOf={filesOf} />
          </Section>
        </div>
      </div>
    </>
  );
}
