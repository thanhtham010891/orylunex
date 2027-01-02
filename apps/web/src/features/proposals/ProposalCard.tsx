import { type ReactNode, useState } from "react";
import { blockingError } from "../../shared/api/refresh";
import { focusOnce } from "../../shared/lib/focus";
import { formatDateTime } from "../../shared/lib/format";
import { QueryError } from "../../shared/ui/Feedback";
import { AskPane } from "../../shared/ui/AskPane";
import { Markdown } from "../../shared/ui/Markdown";
import { allShown } from "../../shared/lib/allShown";
import { Answer } from "./Answer";
import { useProposal } from "./api";
import { about, asksFor, notTried, ofMilestone, proposes, titled, waits } from "./describe";
import { MilestoneTasks } from "./MilestoneTasks";
import { ProposalChanges } from "./ProposalChanges";
import type { OnApplied, ProjectOfProposals, Proposal, ProposalDetail } from "./types";

/**
 * One decision of a PM: what it proposes and why, what would change, and the two answers of a person. `opened`: what would
 * change is shown at once; else a button asks for it, and only then can it be approved. `gone`: it no longer waits: it
 * stays as it was, with what became of it in place of the answers. `plain`: among others in a section;
 * else it is what the page is about.
 */
export function ProposalCard({
  proposal,
  gone,
  opened,
  plain,
  project,
  task,
  above,
  onApplied,
}: {
  proposal: Proposal;
  gone: boolean;
  opened: boolean;
  plain: boolean;
  project?: ProjectOfProposals;
  task?: number;
  /** A word before all of it, when it is not `plain`. */
  above?: ReactNode;
  onApplied?: OnApplied;
}) {
  const [open, setOpen] = useState<"at once" | "asked" | null>(opened ? "at once" : null);
  const { data: now, error } = useProposal(proposal.id, open !== null, gone);
  // The server says what a proposal would change only while it can: what was shown stays, or the page would move.
  const [shown, setShown] = useState<ProposalDetail>();
  if (now && now !== shown && waits(now) && (now.changes.length > 0 || !shown)) setShown(now);
  const problem = now && waits(now) ? now.problem : null;
  const labelId = `proposal-${proposal.id}`;
  const untried = notTried(proposal);
  const { title, rest } = plain ? { title: "", rest: proposal.why } : titled(proposal);
  // On the page of a milestone, its tasks are there already.
  const milestones = open === null ? [] : proposal.milestones.filter((m) => m !== task);
  const [read, setRead] = useState<number[]>([]);
  const tasksRead = milestones.every((m) => read.includes(m));
  const line = (
    <>
      <span id={labelId} className="font-medium text-fg-2">
        {!plain && ofMilestone(proposal) && proposal.state !== "waits_merge"
          ? asksFor(proposal)
          : `${proposes(proposal)}${about(proposal, task)}`}
      </span>
      , {formatDateTime(proposal.created_at)} · proposal {proposal.id}
      {!gone && proposal.waits_for && proposal.state !== "waits_person" && ` · waits for ${proposal.waits_for}`}
    </>
  );
  const matter = (
    <>
      {rest && (
        <div className={plain ? "my-2 text-[13px]" : "mb-4 [&_.md]:text-[15px]"}>
          <Markdown text={rest} plugin={allShown} byAgent />
        </div>
      )}
      {milestones.map((m) => (
        <MilestoneTasks
          key={m}
          of={m}
          onRead={() => setRead((all) => (all.includes(m) ? all : [...all, m]))}
          name={proposal.milestones.length > 1 ? (proposal.tasks.find((t) => t.id === m)?.title ?? "") : undefined}
        />
      ))}
      {untried && (
        <div className="my-4 border-l-[3px] border-warning py-0.5 pl-3.5 text-[13px]">
          <p className="font-semibold text-warning">Not tried yet</p>
          <Markdown text={untried} plugin={allShown} byAgent />
        </div>
      )}
      {open === null ? (
        <button type="button" className="btn btn-sm" disabled={gone} onClick={() => setOpen("asked")}>
          Show what changes
        </button>
      ) : (
        // The button that asked for it is gone: the focus goes on from what it opened.
        <div ref={open === "asked" ? focusOnce : undefined} tabIndex={-1} className="outline-none">
          {blockingError(error, now) ? (
            <QueryError error={error} what="The proposal" compact />
          ) : shown ? (
            <ProposalChanges proposal={{ ...shown, problem }} project={project} />
          ) : (
            !gone && (
              <div role="status">
                <span className="sr-only">Loading what would change</span>
                <div className="skeleton" />
              </div>
            )
          )}
        </div>
      )}
      {shown?.earlier.map(
        (e) =>
          e.state === "sent_back" && (
            <div key={e.id} className="mt-3 border-l-2 border-line pl-3 text-[13px] text-fg-2">
              <p className="text-xs text-muted">
                An earlier one was sent back by {e.decided_by?.name ?? "someone"}, {formatDateTime(e.decided_at)}
              </p>
              <Markdown text={e.reason} />
            </div>
          ),
      )}
    </>
  );
  const answers = (
    <Answer
      proposal={proposal}
      labelId={labelId}
      gone={gone}
      now={now}
      // Nothing is approved unseen, nor when it could not be done.
      ready={!!now && now === shown && !problem && !project?.agents_paused_at && tasksRead}
      onApplied={onApplied}
    />
  );
  if (!plain)
    return (
      <AskPane
        labelledBy={labelId}
        title={title}
        by={proposal.proposer.name}
        line={line}
        above={above}
        answers={answers}
      >
        {matter}
      </AskPane>
    );
  return (
    <li className="min-w-0" aria-labelledby={labelId}>
      <p className="text-xs break-words text-muted">{line}</p>
      {matter}
      <div className="mt-3">{answers}</div>
    </li>
  );
}
