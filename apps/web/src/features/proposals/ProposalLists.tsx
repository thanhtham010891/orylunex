import { useEffect, useRef } from "react";
import { Link, useLocation } from "react-router";
import { blockingError } from "../../shared/api/refresh";
import { QueryError, Section } from "../../shared/ui/Feedback";
import { useProjectProposals, useProposalsForPeople, useTaskProposals } from "./api";
import { proposes } from "./describe";
import { ProposalCard } from "./ProposalCard";
import type { Proposal } from "./types";

/** How many show at once what they would change, where they are the matter: the server tries each one to say it. */
const OPENED = 3;

function Cards({
  proposals,
  opened = OPENED,
  plain = false,
}: {
  proposals: Proposal[];
  opened?: number;
  plain?: boolean;
}) {
  return (
    <ol className={plain ? "grid gap-5" : "grid gap-3"}>
      {proposals.map((p, i) => (
        <ProposalCard key={p.id} proposal={p} opened={i < opened} plain={plain} />
      ))}
    </ol>
  );
}

/** On Waiting for you: the proposals of a project that wait for a person. Nothing while there is none. */
export function WaitingProposals({ project }: { project: number | "none" }) {
  const { data, error } = useProposalsForPeople(project);
  if (blockingError(error, data)) return <QueryError error={error} what="Proposals" />;
  return data?.length ? <Cards proposals={data} /> : null;
}

/** In a project's settings: all that wait, whoever for, each opened by its button. Nothing while there is none. */
export function ProjectProposals({ project }: { project: number }) {
  const { data, error } = useProjectProposals(project);
  if (blockingError(error, data)) return <QueryError error={error} what="Proposals" compact />;
  if (!data?.length) return null;
  return (
    <section aria-labelledby="project-proposals" className="grid gap-3 p-6">
      <h3 id="project-proposals" className="label">
        Waiting proposals
      </h3>
      <Cards proposals={data} opened={0} plain />
    </section>
  );
}

const ON_TASK = "task-proposals";

/** On a task's page: the proposals that name the task, whoever they wait for. Nothing while there is none. */
export function TaskProposals({ task }: { task: number }) {
  const { data, error } = useTaskProposals(task);
  const { hash, key } = useLocation();
  const place = useRef<HTMLDivElement>(null);
  const loaded = !!data?.length;
  // `key`: the link to it chosen again scrolls again.
  useEffect(() => {
    if (loaded && hash === `#${ON_TASK}`) place.current?.scrollIntoView?.({ block: "start" });
  }, [hash, key, loaded]);
  if (blockingError(error, data)) return <QueryError error={error} what="Proposals" />;
  if (!data?.length) return null;
  return (
    <div id={ON_TASK} ref={place} className="scroll-mt-4">
      <Section id="task-proposals-heading" icon="checklist" title="Proposals" count={data.length}>
        <Cards proposals={data} plain />
      </Section>
    </div>
  );
}

/** Under a task's status: that a proposal names it and whom it waits for, a link to it. */
export function TaskProposalLine({ task }: { task: number }) {
  const { data } = useTaskProposals(task);
  const [first, ...more] = data ?? [];
  if (!first) return null;
  return (
    <Link to={`#${ON_TASK}`} className="w-full pt-1 text-xs text-warning hover:underline">
      {proposes(first)}: waits for {first.waits_for}
      {more.length > 0 && `, and ${more.length} more`}
    </Link>
  );
}
