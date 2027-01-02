import { type FormEvent, useId, useState } from "react";
import { describeError } from "../../shared/api/errors";
import { LIMITS, tooLong } from "../../shared/api/limits";
import { focusIfLost } from "../../shared/lib/focus";
import { useActionToast } from "../../shared/ui/Toast";
import { useUnsavedGuard } from "../../shared/ui/useUnsavedGuard";
import { useApprove, useSendBack } from "./api";
import { outcome, waits } from "./describe";
import type { OnApplied, Proposal } from "./types";

/** What a text is written for. */
type Writing = "send_back" | "approve";

/**
 * Approve, at once or with a note, and Send back, which needs a reason; its proposer reads both. Once it no longer waits,
 * what became of it, in the same place. `now`: the proposal as last read. `ready`: it can be approved.
 * `onApplied`: once it was, before anything is read again.
 */
export function Answer({
  proposal,
  labelId,
  gone,
  now,
  ready,
  onApplied,
}: {
  proposal: Proposal;
  labelId: string;
  gone: boolean;
  now?: Proposal;
  ready: boolean;
  onApplied?: OnApplied;
}) {
  const { toast } = useActionToast();
  const approve = useApprove((done) => {
    if (done.state !== "applied") return;
    toast("Approved: the changes are made");
    onApplied?.(proposal);
  });
  const sendBack = useSendBack();
  const [writing, setWriting] = useState<Writing | null>(null);
  const [text, setText] = useState("");
  const [cancelled, setCancelled] = useState<Writing | null>(null);
  const hintId = useId();
  const noting = writing === "approve";
  const over = tooLong(text, LIMITS.proposalAnswer);
  const busy = approve.isPending || sendBack.isPending;
  const mine = approve.data ?? sendBack.data;
  const ended = mine ?? (now && !waits(now) ? now : gone ? proposal : undefined);
  const tried = !!mine || !!approve.error || !!sendBack.error;
  const { error, isPending } = noting ? approve : sendBack;
  const cannot = !text.trim() || !!over || busy || (noting && !ready);
  const guard = useUnsavedGuard(!!text.trim() && !ended, "What you wrote to a proposal is not sent, and will be lost.");

  function agree() {
    approve.mutate({ id: proposal.id });
  }

  function write(what: Writing) {
    approve.reset(); // what a try before said is not about this one
    sendBack.reset();
    setWriting(what);
  }

  function stop() {
    setCancelled(writing);
    setWriting(null);
    setText("");
  }

  function submit(event?: FormEvent) {
    event?.preventDefault();
    if (cannot || ended) return;
    if (noting) approve.mutate({ id: proposal.id, note: text });
    else
      sendBack.mutate(
        { id: proposal.id, reason: text },
        { onSuccess: () => toast(`Sent back to ${proposal.proposer.name}`) },
      );
  }

  // As high as the buttons it takes the place of. The toast says one's own, but for one that changed nothing.
  const became = (
    <div aria-live={busy || (mine && mine.state !== "void") ? "off" : "polite"}>
      {ended && (
        <div
          ref={tried ? focusIfLost : undefined}
          tabIndex={-1}
          className="flex min-h-7 flex-wrap items-center justify-end gap-x-1 text-[13px] text-fg-2 outline-none"
        >
          <p
            className={`min-w-0 break-words whitespace-pre-line ${ended.state === "void" ? "text-warning" : "font-medium"}`}
          >
            {outcome(ended)}
          </p>
          {ended.state !== "void" && ended.reason && !mine && (
            <p className="line-clamp-2 min-w-0 break-words">{ended.reason}</p>
          )}
        </div>
      )}
    </div>
  );
  if (!writing)
    return (
      <div>
        {became}
        {approve.error && !ended && (
          <p role="alert" className="mb-2 text-[13px] text-danger">
            Could not approve. {describeError(approve.error)}
          </p>
        )}
        {!ended && (
          <div className="flex flex-wrap justify-end gap-2">
            {proposal.state !== "waits_merge" && (
              <button
                type="button"
                className="btn btn-ghost max-sm:w-full"
                aria-describedby={labelId}
                ref={cancelled === "approve" ? focusIfLost : undefined}
                disabled={busy || !ready}
                onClick={() => write("approve")}
              >
                Approve with a note
              </button>
            )}
            <button
              type="button"
              className="btn"
              aria-describedby={labelId}
              ref={cancelled === "send_back" || (cancelled && !ready) ? focusIfLost : undefined}
              disabled={busy}
              onClick={() => write("send_back")}
            >
              Send back
            </button>
            {/* One that waits for its merge is agreed already. */}
            {proposal.state !== "waits_merge" && (
              <button
                type="button"
                className="btn btn-primary"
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
    <form onSubmit={submit} className="grid gap-2">
      <textarea
        aria-label={noting ? `Note for approving proposal ${proposal.id}` : `Why proposal ${proposal.id} is sent back`}
        aria-describedby={noting && !ended ? hintId : undefined}
        placeholder={`${noting ? "What should it keep in mind?" : "What should change?"} ${proposal.proposer.name} reads it.`}
        className="input min-h-16 resize-y py-2 text-[15px]"
        rows={3}
        // Opened by its button: the next thing to do is to write.
        ref={focusOnce}
        value={text}
        // What was typed stays to be copied, when somebody else decided first.
        readOnly={!!ended}
        onChange={(e) => setText(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) submit();
        }}
      />
      {noting && !ended && (
        <p id={hintId} className="text-xs text-muted">
          For this time only. What should always hold belongs in the project's description.
        </p>
      )}
      {over && <p className="text-[13px] text-danger">{over}</p>}
      {error && !ended && (
        <p className="text-[13px] text-danger">
          {noting ? "Could not approve." : "Could not send back."} {describeError(error)}
        </p>
      )}
      {became}
      {!ended && (
        <div className="flex justify-end gap-2">
          <button type="button" className="btn" disabled={busy} onClick={stop}>
            Cancel
          </button>
          <button type="submit" className="btn btn-primary" aria-describedby={labelId} disabled={cannot}>
            {noting ? (isPending ? "Approving…" : "Approve") : isPending ? "Sending back…" : "Send back"}
          </button>
        </div>
      )}
      {guard}
    </form>
  );
}

const focusOnce = (box: HTMLTextAreaElement | null) => box?.focus();
