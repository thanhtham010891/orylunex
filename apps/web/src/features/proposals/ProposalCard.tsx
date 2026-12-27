import { type FormEvent, useState } from "react";
import { describeError } from "../../shared/api/errors";
import { LIMITS, tooLong } from "../../shared/api/limits";
import { blockingError } from "../../shared/api/refresh";
import { formatDateTime } from "../../shared/lib/format";
import { QueryError } from "../../shared/ui/Feedback";
import { Markdown } from "../../shared/ui/Markdown";
import { useActionToast } from "../../shared/ui/Toast";
import { useUnsavedGuard } from "../../shared/ui/useUnsavedGuard";
import { useApprove, useProposal, useSendBack } from "./api";
import { proposes } from "./describe";
import { ProposalChanges } from "./ProposalChanges";
import type { Proposal } from "./types";

/**
 * One decision of a PM that waits: what it proposes and why, what would change, and the two answers of a person.
 * `opened`: what would change is shown at once; else a button asks for it, and only then can it be approved. `plain`: in
 * a section, which is a card already.
 */
export function ProposalCard({ proposal, opened, plain }: { proposal: Proposal; opened: boolean; plain: boolean }) {
  const [open, setOpen] = useState(opened);
  const { data: detail, error } = useProposal(proposal.id, open);
  const labelId = `proposal-${proposal.id}`;
  const merging = proposal.state === "waits_merge";
  return (
    <li className={plain ? "" : "card px-4 py-3.5"} aria-labelledby={labelId}>
      <p className="text-xs text-muted">
        <span id={labelId} className="font-medium text-fg-2">
          {proposes(proposal)}
        </span>
        , {formatDateTime(proposal.created_at)}
        {proposal.waits_for && proposal.state !== "waits_person" && ` · waits for ${proposal.waits_for}`}
      </p>
      <div className="my-2 text-[13px]">
        <Markdown text={proposal.why} />
      </div>
      {!open ? (
        <button type="button" className="btn btn-sm" onClick={() => setOpen(true)}>
          Show what changes
        </button>
      ) : blockingError(error, detail) ? (
        <QueryError error={error} what="The proposal" compact />
      ) : detail ? (
        <ProposalChanges proposal={detail} />
      ) : (
        <div className="skeleton" aria-hidden="true" />
      )}
      {detail?.earlier.map(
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
      <Answer proposal={proposal} ready={!!detail} canApprove={!merging} />
    </li>
  );
}

/** Approve and Send back, which needs a reason its proposer reads. */
function Answer({ proposal, ready, canApprove }: { proposal: Proposal; ready: boolean; canApprove: boolean }) {
  const approve = useApprove();
  const sendBack = useSendBack();
  const { toast, fail } = useActionToast();
  const [reason, setReason] = useState<string | null>(null);
  const over = tooLong(reason ?? "", LIMITS.sendBackReason);
  const busy = approve.isPending || sendBack.isPending;
  const guard = useUnsavedGuard(!!reason?.trim() && !sendBack.isSuccess);

  function agree() {
    approve.mutateAsync(proposal.id).then((done) => {
      if (done.state === "void") toast(`Nothing was changed. ${done.reason}`, { type: "error" });
      else toast("Approved: the changes are made");
    }, fail);
  }

  function submit(event?: FormEvent) {
    event?.preventDefault();
    if (!reason?.trim() || over || busy) return;
    sendBack.mutate({ id: proposal.id, reason }, { onSuccess: () => toast(`Sent back to ${proposal.proposer.name}`) });
  }

  if (reason === null)
    return (
      <div className="mt-3 flex justify-end gap-2">
        <button type="button" className="btn btn-sm" disabled={busy} onClick={() => setReason("")}>
          Send back
        </button>
        {canApprove && (
          <button
            type="button"
            className="btn btn-primary btn-sm"
            // Nothing is approved unseen.
            disabled={busy || !ready}
            onClick={agree}
          >
            {approve.isPending ? "Approving…" : "Approve"}
          </button>
        )}
      </div>
    );
  return (
    <form onSubmit={submit} className="mt-3 grid gap-2">
      <textarea
        aria-label={`Why proposal ${proposal.id} is sent back`}
        placeholder={`What should change? ${proposal.proposer.name} reads it.`}
        className="input min-h-16 resize-y py-2 text-[13px]"
        rows={2}
        // Opened by its button: the next thing to do is to write.
        ref={focusOnce}
        value={reason}
        onChange={(e) => setReason(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) submit();
        }}
      />
      {over && <p className="text-[13px] text-danger">{over}</p>}
      {sendBack.error && (
        <p className="text-[13px] text-danger">Could not send back. {describeError(sendBack.error)}</p>
      )}
      <div className="flex justify-end gap-2">
        <button type="button" className="btn btn-sm" disabled={busy} onClick={() => setReason(null)}>
          Cancel
        </button>
        <button type="submit" className="btn btn-primary btn-sm" disabled={!reason.trim() || !!over || busy}>
          {sendBack.isPending ? "Sending back…" : "Send back"}
        </button>
      </div>
      {guard}
    </form>
  );
}

const focusOnce = (box: HTMLTextAreaElement | null) => box?.focus();
