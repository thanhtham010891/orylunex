import { useState } from "react";
import { formatDateTime, formatDay, plural } from "../../shared/lib/format";
import { ConfirmDialog } from "../../shared/ui/ConfirmDialog";
import { useActionToast } from "../../shared/ui/Toast";
import { useBaselineMutations } from "./api";
import { countsWorkingDays } from "./chartParts";
import type { Timeline } from "./types";

/** How far the plan's end moved since the baseline: "3 working days later", "on time". */
export function slipText(days: number, working: boolean): string {
  if (days === 0) return "on the same day";
  return `${plural(Math.abs(days), working ? "working day" : "day")} ${days > 0 ? "later" : "earlier"}`;
}

/**
 * A project's baseline: when it was saved and how far the plan's end moved since,
 * with buttons to save it again or remove it.
 */
export function BaselineBar({ projectId, data }: { projectId: number; data: Timeline }) {
  const { save, clear } = useBaselineMutations(projectId);
  const { run } = useActionToast();
  const [confirm, setConfirm] = useState<"save" | "clear" | null>(null);
  const baseline = data.baseline;
  const busy = save.isPending || clear.isPending;
  const saveNow = () =>
    run(
      () => save.mutateAsync(),
      (r) => `Baseline saved with the dates of ${plural(r.tasks, "task")}`,
    );

  return (
    <section
      aria-label="Baseline"
      className="mb-4 flex flex-wrap items-center gap-x-4 gap-y-2 rounded-xl border border-line bg-surface px-4 py-3 text-[13px]"
    >
      <p className="min-w-0 flex-1 text-fg-2">
        {!baseline ? (
          "No baseline yet. Save today's dates as the baseline to see later how far the plan has moved."
        ) : (
          <>
            <span className="font-medium text-fg">Baseline</span> saved {formatDateTime(baseline.saved_at)}.{" "}
            {baseline.end_now && baseline.slip_days !== null ? (
              <>
                The plan now ends {formatDay(baseline.end_now)},{" "}
                <span className={baseline.slip_days > 0 ? "font-semibold text-warning" : "font-semibold text-success"}>
                  {slipText(baseline.slip_days, countsWorkingDays(data))}
                </span>{" "}
                than the baseline&apos;s {formatDay(baseline.end)}.
              </>
            ) : (
              <>No task has a due date now; the baseline ended {formatDay(baseline.end)}.</>
            )}
          </>
        )}
      </p>
      <div className="flex gap-2">
        <button
          type="button"
          className="btn btn-sm"
          disabled={busy || !data.range}
          title={data.range ? undefined : "Give tasks a due date first"}
          onClick={() => (baseline ? setConfirm("save") : void saveNow())}
        >
          {baseline ? "Update baseline" : "Save baseline"}
        </button>
        {baseline && (
          <button type="button" className="btn btn-sm" disabled={busy} onClick={() => setConfirm("clear")}>
            Remove
          </button>
        )}
      </div>
      <ConfirmDialog
        open={confirm !== null}
        title={confirm === "clear" ? "Remove the baseline?" : "Update the baseline?"}
        message={
          confirm === "clear"
            ? "The timeline will no longer compare the plan with the dates kept in the baseline."
            : "Today's dates replace the ones kept in the baseline; the plan will be compared with them from now on."
        }
        confirmText={confirm === "clear" ? "Remove" : "Update"}
        danger={confirm === "clear"}
        onCancel={() => setConfirm(null)}
        onConfirm={() => {
          const action = confirm;
          setConfirm(null);
          if (action === "clear") void run(() => clear.mutateAsync(), "Baseline removed");
          else void saveNow();
        }}
      />
    </section>
  );
}
