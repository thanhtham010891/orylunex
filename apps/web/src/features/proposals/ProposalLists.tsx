import { useEffect, useRef } from "react";
import { Link, useLocation } from "react-router";
import { blockingError } from "../../shared/api/refresh";
import { type Kept, useKept } from "../../shared/lib/useKept";
import { QueryError } from "../../shared/ui/Feedback";
import { Section } from "../../shared/ui/Section";
import type { InboxSource } from "../../shared/ui/Inbox";
import { useProjectProposals, useProposalsForPeople, useTaskProposals } from "./api";
import { about, ofMilestone, proposes, titled, waits } from "./describe";
import { ProposalCard } from "./ProposalCard";
import type { OnApplied, ProjectOfProposals, Proposal } from "./types";

const Paused = () => (
  <p className="mb-3 text-[13px] text-warning">
    The agents are paused: to approve, resume them in the settings of the project.
  </p>
);

/** `of`: the project they are in, once it is read. `task`: the task whose page they are on. `opened`: whether they show
 * at once what they would change: the server tries each one to say it. */
function Cards({
  kept,
  of,
  task,
  opened,
  onApplied,
}: {
  kept: Kept<Proposal>[];
  of?: ProjectOfProposals;
  task?: number;
  opened: number;
  onApplied?: OnApplied;
}) {
  return (
    <>
      {!!of?.agents_paused_at && kept.some((k) => !k.gone && k.item.state === "waits_person") && <Paused />}
      <ol className="grid gap-5">
        {kept.map(({ item: proposal, gone }, i) => (
          <ProposalCard
            key={proposal.id}
            proposal={proposal}
            gone={gone}
            opened={i < opened}
            plain
            project={of}
            task={task}
            onApplied={onApplied}
          />
        ))}
      </ol>
    </>
  );
}

/** One that is what the page, or its open card, is about. */
function Alone({ kept: { item, gone }, of }: { kept: Kept<Proposal>; of?: ProjectOfProposals }) {
  return (
    <ProposalCard
      proposal={item}
      gone={gone}
      opened
      plain={false}
      project={of}
      above={!!of?.agents_paused_at && !gone && item.state === "waits_person" && <Paused />}
    />
  );
}

/** On Waiting for you: the proposals of a project that wait for a person, and those that did since the page was opened. */
export function useProposalItems(project: number | "none", of?: ProjectOfProposals): InboxSource {
  const { data, error, isLoading } = useProposalsForPeople(project);
  return {
    what: "Proposals",
    isLoading,
    error: blockingError(error, data),
    items: useKept(data).map((kept) => ({
      key: `proposal-${kept.item.id}`,
      kind: ofMilestone(kept.item) ? "Milestone" : "Proposal",
      icon: ofMilestone(kept.item) ? "diamond" : "checklist",
      at: kept.item.created_at,
      title: titled(kept.item).title,
      gone: kept.gone,
      pane: <Alone kept={kept} of={of} />,
    })),
  };
}

/** In a project's settings: all that wait, whoever for, each opened by its button. Nothing while there is none. */
export function ProjectProposals({ project, of }: { project: number; of?: ProjectOfProposals }) {
  const { data, error } = useProjectProposals(project);
  const kept = useKept(data);
  if (blockingError(error, data)) return <QueryError error={error} what="Proposals" compact />;
  if (!kept.length) return null;
  return (
    <section aria-labelledby="project-proposals" className="grid gap-3 px-4 py-5">
      <h3 id="project-proposals" className="label">
        Waiting proposals
      </h3>
      <Cards kept={kept} of={of} opened={0} />
    </section>
  );
}

/** On a page of its own, also once it was answered. */
export function OneProposal({ proposal, of }: { proposal: Proposal; of?: ProjectOfProposals }) {
  const [kept] = useKept(waits(proposal) ? [proposal] : []);
  return (
    <div className="card overflow-clip">
      <Alone kept={{ item: proposal, gone: !waits(proposal) || !!kept?.gone }} of={of} />
    </div>
  );
}

/** How many show at once what they would change, where they are the matter. */
const OPENED = 3;
const ON_TASK = "task-proposals";

/** On the page of a task, or a page of the wiki: the proposals that name it, whoever they wait for. Nothing while there is none. */
export function TaskProposals({
  task,
  of,
  onApplied,
}: {
  task: number;
  of?: ProjectOfProposals;
  onApplied?: OnApplied;
}) {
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
        <Cards kept={kept} of={of} task={task} opened={OPENED} onApplied={onApplied} />
      </Section>
    </div>
  );
}

/** Under a task's status, or the title of a page of the wiki: that a proposal names it and whom it waits for, a link to it. */
export function TaskProposalLine({ task }: { task: number }) {
  const { data } = useTaskProposals(task);
  const [first, ...more] = data ?? [];
  if (!first) return null;
  return (
    <Link to={`#${ON_TASK}`} className="w-full pt-1 text-xs [overflow-wrap:anywhere] text-warning hover:underline">
      {proposes(first)}
      {about(first, task)}: waits for {first.waits_for}
      {more.length > 0 && `, and ${more.length} more`}
    </Link>
  );
}
