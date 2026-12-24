import { ConfirmDialog } from "../../../shared/ui/ConfirmDialog";
import type { Task } from "../types";
import { useTaskActions } from "../useTaskActions";
import { keepListFocus } from "./useListKeys";

/** Asks before a run is skipped: reopening it later does not take back the next run its schedule made. */
export function SkipRunDialog({ task, from, onClose }: { task: Task; from: Element | null; onClose: () => void }) {
  const { skip, busy } = useTaskActions();
  return (
    <ConfirmDialog
      open
      title="Skip this run?"
      message={`Run #${task.schedule?.run_no ?? ""} of "${task.title}" will not be done, and its schedule makes the next run. Reopening it later does not take that run back.`}
      confirmText="Skip run"
      danger={false}
      busy={busy}
      onCancel={onClose}
      onConfirm={() => {
        const refocus = keepListFocus(from);
        void skip(task).then(() => {
          onClose();
          refocus();
        });
      }}
    />
  );
}
