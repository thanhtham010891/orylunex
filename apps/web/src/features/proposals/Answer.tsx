import { type FormEvent, useState } from "react";
import { describeError } from "../../shared/api/errors";
import { LIMITS, tooLong } from "../../shared/api/limits";
import { useActionToast } from "../../shared/ui/Toast";
import { useUnsavedGuard } from "../../shared/ui/useUnsavedGuard";
import { useApprove, useSendBack } from "./api";
import { outcome, waits } from "./describe";
import type { Proposal } from "./types";

/**
 * Approve and Send back, which needs a reason its proposer reads; once it no longer waits, what became of it, in the same
 * place. `now`: the proposal as last read. `ready`: it can be approved.
 */
export function Answer({
  proposal,
  labelId,
  gone,
  now,
  ready,
}: {
  proposal: Proposal;
  labelId: string;
  gone: boolean;
  now?: Proposal;
  ready: boolean;
}) {
  const approve = useApprove();
  const sendBack = useSendBack();
  const { toast, fail } = useActionToast();
  const [reason, setReason] = useState<string | null>(null);
  const [cancelled, setCancelled] = useState(false);
  const over = tooLong(reason ?? "", LIMITS.sendBackReason);
  const busy = approve.isPending || sendBack.isPending;
  const mine = approve.data ?? sendBack.data;
  const ended = mine ?? (now && !waits(now) ? now : gone ? proposal : undefined);
  const guard = useUnsavedGuard(!!reason?.trim() && !ended);

  function agree() {
    approve.mutateAsync(proposal.id).then((done) => {
      if (done.state === "applied") toast("Approved: the changes are made");
    }, fail);
  }

  function submit(event?: FormEvent) {
    event?.preventDefault();
    if (!reason?.trim() || over || busy || ended) return;
    sendBack.mutate({ id: proposal.id, reason }, { onSuccess: () => toast(`Sent back to ${proposal.proposer.name}`) });
  }

  // As high as the buttons it takes the place of. The toast says one's own.
  const became = (
    <div aria-live={busy || mine ? "off" : "polite"}>
      {ended && (
        <div
          ref={mine && focusIfLost}
          tabIndex={-1}
          className="flex min-h-7 flex-wrap items-center justify-end gap-x-1 text-[13px] text-fg-2 outline-none"
        >
          <p className={`min-w-0 break-words ${ended.state === "void" ? "text-warning" : "font-medium"}`}>
            {outcome(ended)}
          </p>
          {ended.state === "sent_back" && !mine && <p className="line-clamp-2 min-w-0 break-words">{ended.reason}</p>}
        </div>
      )}
    </div>
  );
  if (reason === null)
    return (
      <div className="mt-3">
        {became}
        {!ended && (
          <div className="flex justify-end gap-2">
            <button
              type="button"
              className="btn btn-sm"
              aria-describedby={labelId}
              ref={cancelled ? focusIfLost : undefined}
              disabled={busy}
              onClick={() => setReason("")}
            >
              Send back
            </button>
            {/* One that waits for its merge is agreed already. */}
            {proposal.state !== "waits_merge" && (
              <button
                type="button"
                className="btn btn-primary btn-sm"
                aria-describedby={labelId}
                disabled={busy || !ready}
                onClick={agree}
              >
                {approve.isPending ? "Approving…" : "Approve"}
              </button>
            )}
          </div>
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
        // What was typed stays to be copied, when somebody else decided first.
        readOnly={!!ended}
        onChange={(e) => setReason(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) submit();
        }}
      />
      {over && <p className="text-[13px] text-danger">{over}</p>}
      {sendBack.error && !ended && (
        <p className="text-[13px] text-danger">Could not send back. {describeError(sendBack.error)}</p>
      )}
      {became}
      {!ended && (
        <div className="flex justify-end gap-2">
          <button
            type="button"
            className="btn btn-sm"
            disabled={busy}
            onClick={() => {
              setCancelled(true);
              setReason(null);
            }}
          >
            Cancel
          </button>
          <button
            type="submit"
            className="btn btn-primary btn-sm"
            aria-describedby={labelId}
            disabled={!reason.trim() || !!over || busy}
          >
            {sendBack.isPending ? "Sending back…" : "Send back"}
          </button>
        </div>
      )}
      {guard}
    </form>
  );
}

const focusOnce = (box: HTMLTextAreaElement | null) => box?.focus();

/** For what takes the place of the button that had the focus; not when the person went on to something else. */
const focusIfLost = (box: HTMLElement | null) => {
  if (!document.activeElement || document.activeElement === document.body) box?.focus({ preventScroll: true });
};
