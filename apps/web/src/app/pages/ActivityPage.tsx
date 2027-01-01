import { useState } from "react";
import { Link, useSearchParams } from "react-router";
import { useHasLead } from "../../features/agents";
import { filesOf } from "../../features/attachments";
import { ACTIVITY_KINDS, ActivityFeed, type ActivityKind } from "../../features/history";
import { useProjects } from "../../features/projects";
import { KindFilter, TeamTable } from "../../features/team";
import { useActors } from "../../features/tasks";
import { useLatestEvent } from "../../shared/api/liveUpdates";
import { PageHeader } from "../../shared/ui/Feedback";
import { Icon } from "../../shared/ui/Icon";
import { useScope } from "./scope";

/** A positive id from the address, or none. */
const idParam = (value: string | null) => (value && /^[1-9]\d*$/.test(value) ? Number(value) : undefined);

/** A kind of event from the address, or none (everything). */
const kindParam = (value: string | null) => ACTIVITY_KINDS.find((k) => k === value);

/** A project manager without a description and without work stops at once, and only its log says why. */
function NoDescription({ project }: { project: number }) {
  const { data: projects } = useProjects();
  const empty = projects?.find((p) => p.id === project)?.description.trim() === "";
  const led = useHasLead(empty ? project : undefined);
  if (!empty || !led) return null;
  return (
    <p
      role="status"
      className="mb-4 rounded-lg border border-warning/30 bg-warning-soft px-4 py-2.5 text-[13px] text-warning"
    >
      This project has no description, which its project manager plans from.{" "}
      <Link to={`/projects/${project}`} className="font-medium underline">
        Write what to build
      </Link>
    </p>
  );
}

/** The activity of a project, or of Home: of everybody, or of one who is chosen among the cards of who works there. */
export function ActivityPage() {
  const { project, crumbs } = useScope("Activity");
  const latest = useLatestEvent();
  const [params, setParams] = useSearchParams();
  const actor = idParam(params.get("actor"));
  const kind = kindParam(params.get("kind"));
  const [choosing, setChoosing] = useState(false);
  const chosen = useActors().data?.find((a) => a.id === actor);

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
    <div className="mx-auto max-w-[760px]">
      <PageHeader title="Activity" crumbs={crumbs} />
      {typeof project === "number" && <NoDescription project={project} />}
      <div className="mb-6 flex flex-wrap gap-x-4 gap-y-2">
        <KindFilter kind={kind} onChange={(k) => show("kind", k)} />
        <button
          type="button"
          aria-expanded={choosing}
          onClick={() => setChoosing(!choosing)}
          className={`inline-flex max-w-full cursor-pointer items-center gap-1.5 rounded-full border px-3 py-1 text-[13px] hover:text-fg ${actor === undefined ? "border-line bg-surface text-fg-2" : "border-primary bg-primary-soft text-primary"}`}
        >
          <span className="truncate">{actor === undefined ? "Everybody" : (chosen?.name ?? "One of them")}</span>
          <Icon
            name="chevronRight"
            className={`size-3.5 transition-transform ${choosing ? "-rotate-90" : "rotate-90"}`}
          />
        </button>
      </div>
      {choosing && (
        <section aria-label="People and agents" className="mb-7">
          <TeamTable
            project={project}
            selected={actor}
            onSelect={(id) => {
              show("actor", id);
              setChoosing(false);
            }}
          />
        </section>
      )}
      <section aria-label="Activity">
        <ActivityFeed filters={{ actor, project, kind }} latest={latest} filesOf={filesOf} />
      </section>
    </div>
  );
}
