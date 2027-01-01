import { useEffect, useRef } from "react";
import { Link, useLocation } from "react-router";
import { blockingError } from "../../shared/api/refresh";
import { type Kept, useKept } from "../../shared/lib/useKept";
import { QueryError, Section } from "../../shared/ui/Feedback";
import { useProjectProposals, useProposalsForPeople, useTaskProposals } from "./api";
import { proposes, waits } from "./describe";
import { ProposalCard } from "./ProposalCard";
import type { ProjectOfProposals, Proposal } from "./types";

/** How many show at once what they would change, where they are the matter: the server tries each one to say it. */
const OPENED = 3;

/** `of`: the project they are in, once it is read. `task`: the task whose page they are on. */
function Cards({
  kept,
  of,
  task,
  opened = OPENED,
  plain = false,
}: {
  kept: Kept<Proposal>[];
  of?: ProjectOfProposals;
  task?: number;
  opened?: number;
  plain?: boolean;
}) {
  const paused = !!of?.agents_paused_at;
  return (
    <>
      {paused && kept.some((k) => !k.gone && k.item.state === "waits_person") && (
        <p className="text-[13px] text-warning">
          The agents are paused: to approve, resume them in the settings of the project.
        </p>
      )}
      <ol className={plain ? "grid gap-5" : "grid gap-3"}>
        {kept.map(({ item: proposal, gone }, i) => (
          <ProposalCard
            key={proposal.id}
            proposal={proposal}
            gone={gone}
            opened={i < opened}
            plain={plain}
            project={of}
            task={task}
          />
        ))}
      </ol>
    </>
  );
}

/** On Waiting for you: the proposals of a project that wait for a person, and those that did since the page was opened.
 * Nothing while there is none. */
export function WaitingProposals({ project, of }: { project: number | "none"; of?: ProjectOfProposals }) {
  const { data, error } = useProposalsForPeople(project);
  const kept = useKept(data);
  if (blockingError(error, data)) return <QueryError error={error} what="Proposals" />;
  return kept.length ? <Cards kept={kept} of={of} /> : null;
}

/** In a project's settings: all that wait, whoever for, each opened by its button. Nothing while there is none. */
export function ProjectProposals({ project, of }: { project: number; of?: ProjectOfProposals }) {
  const { data, error } = useProjectProposals(project);
  const kept = useKept(data);
  if (blockingError(error, data)) return <QueryError error={error} what="Proposals" compact />;
  if (!kept.length) return null;
  return (
    <section aria-labelledby="project-proposals" className="grid gap-3 p-6">
      <h3 id="project-proposals" className="label">
        Waiting proposals
      </h3>
      <Cards kept={kept} of={of} opened={0} plain />
    </section>
  );
}

/** On a page of its own, also once it was answered. */
export function OneProposal({ proposal, of }: { proposal: Proposal; of?: ProjectOfProposals }) {
  const [kept] = useKept(waits(proposal) ? [proposal] : []);
  return <Cards kept={[{ item: proposal, gone: !waits(proposal) || !!kept?.gone }]} of={of} />;
}

const ON_TASK = "task-proposals";

/** On a task's page: the proposals that name the task, whoever they wait for. Nothing while there is none. */
export function TaskProposals({ task, of }: { task: number; of?: ProjectOfProposals }) {
  const { data, error } = useTaskProposals(task);
  const kept = useKept(data);
  const { hash, key } = useLocation();
  const place = useRef<HTMLDivElement>(null);
  const loaded = !!data?.length;
  // `key`: the link to it chosen again scrolls again.
  useEffect(() => {
    if (loaded && hash === `#${ON_TASK}`) place.current?.scrollIntoView?.({ block: "start" });
  }, [hash, key, loaded]);
  if (blockingError(error, data)) return <QueryError error={error} what="Proposals" />;
  if (!kept.length) return null;
  return (
    <div id={ON_TASK} ref={place} className="scroll-mt-4">
      <Section
        id="task-proposals-heading"
        icon="checklist"
        title="Proposals"
        count={data?.length || null}
        bodyClassName="grid gap-3 px-4 py-3.5"
      >
        <Cards kept={kept} of={of} task={task} plain />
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
