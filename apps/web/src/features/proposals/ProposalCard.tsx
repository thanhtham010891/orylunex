import { useState } from "react";
import { blockingError } from "../../shared/api/refresh";
import { focusOnce } from "../../shared/lib/focus";
import { formatDateTime } from "../../shared/lib/format";
import { QueryError } from "../../shared/ui/Feedback";
import { Markdown } from "../../shared/ui/Markdown";
import { allShown } from "../../shared/lib/allShown";
import { Answer } from "./Answer";
import { useProposal } from "./api";
import { about, notTried, proposes, waits } from "./describe";
import { ProposalChanges } from "./ProposalChanges";
import type { ProjectOfProposals, Proposal, ProposalDetail } from "./types";

/**
 * One decision of a PM: what it proposes and why, what would change, and the two answers of a person. `opened`: what would
 * change is shown at once; else a button asks for it, and only then can it be approved. `gone`: it no longer waits: it
 * stays as it was, with what became of it in place of the answers. `plain`: in a section, which is a card already.
 */
export function ProposalCard({
  proposal,
  gone,
  opened,
  plain,
  project,
  task,
}: {
  proposal: Proposal;
  gone: boolean;
  opened: boolean;
  plain: boolean;
  project?: ProjectOfProposals;
  task?: number;
}) {
  const [open, setOpen] = useState<"at once" | "asked" | null>(opened ? "at once" : null);
  const { data: now, error } = useProposal(proposal.id, open !== null, gone);
  // The server says what a proposal would change only while it can: what was shown stays, or the page would move.
  const [shown, setShown] = useState<ProposalDetail>();
  if (now && now !== shown && waits(now) && (now.changes.length > 0 || !shown)) setShown(now);
  const problem = now && waits(now) ? now.problem : null;
  const labelId = `proposal-${proposal.id}`;
  const untried = notTried(proposal);
  return (
    <li className={plain ? "min-w-0" : "card min-w-0 px-4 py-3.5"} aria-labelledby={labelId}>
      <p className="text-xs break-words text-muted">
        <span id={labelId} className="font-medium text-fg-2">
          {proposes(proposal)}
          {about(proposal, task)}
        </span>
        , {formatDateTime(proposal.created_at)} · proposal {proposal.id}
        {!gone && proposal.waits_for && proposal.state !== "waits_person" && ` · waits for ${proposal.waits_for}`}
      </p>
      <div className="my-2 text-[13px]">
        <Markdown text={proposal.why} plugin={allShown} byAgent />
      </div>
      {untried && (
        <div className="mb-3 rounded-lg border border-warning/30 bg-warning-soft px-3 py-2 text-[13px] text-warning">
          <p className="font-semibold">Not tried yet:</p>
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
      <Answer
        proposal={proposal}
        labelId={labelId}
        gone={gone}
        now={now}
        // Nothing is approved unseen, nor when it could not be done.
        ready={!!now && now === shown && !problem && !project?.agents_paused_at}
      />
    </li>
  );
}
