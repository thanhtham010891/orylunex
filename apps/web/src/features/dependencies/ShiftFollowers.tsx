import { useQueryClient } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { ApiError } from "../../shared/api/http";
import { keys } from "../../shared/api/keys";
import { formatDay, plural } from "../../shared/lib/format";
import { ConfirmDialog } from "../../shared/ui/ConfirmDialog";
import { useActionToast } from "../../shared/ui/Toast";
import type { DueMove } from "../tasks";
import { useShiftFollowers, useShiftPreview } from "./api";

/** Tasks listed by name in the dialog; the others are counted. */
const LISTED = 8;

/**
 * After the due date of a task moved, offers to move the unfinished tasks that wait for it by as many working days.
 * Shows nothing when no task would move. `onDone` closes it.
 */
export function ShiftFollowers({
  task,
  move,
  onDone,
}: {
  task: { id: number; title: string };
  move: DueMove | null;
  onDone: () => void;
}) {
  // While the move is sent, the dialog is hidden and its preview stopped: the refresh after the move must not ask
  // for it again.
  const [sending, setSending] = useState(false);
  const preview = useShiftPreview(task.id, sending ? null : move);
  const shift = useShiftFollowers(task.id);
  const queryClient = useQueryClient();
  const { toast, fail } = useActionToast();
  const plan = preview.data;
  const close = () => {
    setSending(false); // ready for the next move: the page may keep this component
    onDone();
  };
  // Nothing to offer (no task follows, or the preview failed): the move is done with, so the page forgets it.
  const nothing = !!move && !sending && (preview.isError || plan?.tasks.length === 0);
  useEffect(() => {
    if (nothing) onDone();
  }, [nothing, onDone]);
  if (!move || sending || !plan || plan.tasks.length === 0) return null;

  const days = plural(Math.abs(plan.days), "working day");
  const later = plan.days > 0;
  const count = plural(plan.tasks.length, "task");
  return (
    <ConfirmDialog
      open
      title="Move the tasks that follow?"
      message={`"${task.title}" is now due ${days} ${later ? "later" : "earlier"}. ${count} ${plan.tasks.length === 1 ? "waits" : "wait"} for it: move ${plan.tasks.length === 1 ? "it" : "them"} by ${days} too?`}
      confirmText={`Move ${count}`}
      cancelText="Keep their dates"
      danger={false}
      onCancel={onDone}
      onConfirm={() => {
        setSending(true);
        shift.mutateAsync({ move, preview: plan }).then(
          () => {
            toast(`Moved ${count} by ${days}`);
            close();
          },
          (err: unknown) => {
            fail(err);
            if (err instanceof ApiError && err.code === "followers_changed") {
              // Asked again with a new preview, never with the one that is out of date.
              queryClient.removeQueries({ queryKey: keys.shiftPreview(task.id, move.from, move.to) });
              setSending(false);
            } else close();
          },
        );
      }}
    >
      <ul className="mb-3 grid gap-1 text-[13px]">
        {plan.tasks.slice(0, LISTED).map((t) => (
          <li key={t.id} className="flex justify-between gap-3">
            <span className="min-w-0 truncate">{t.title}</span>
            {t.due && (
              <span className="shrink-0 text-muted">
                {formatDay(t.due.from)} → {formatDay(t.due.to)}
              </span>
            )}
          </li>
        ))}
        {plan.tasks.length > LISTED && <li className="text-muted">and {plan.tasks.length - LISTED} more</li>}
      </ul>
      {plan.last_due && (
        <p className="mb-5 text-[13px] text-fg-2">
          The last of them is due {formatDay(plan.last_due.to)}, instead of {formatDay(plan.last_due.from)}.
        </p>
      )}
    </ConfirmDialog>
  );
}
