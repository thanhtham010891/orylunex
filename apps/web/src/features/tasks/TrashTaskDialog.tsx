import { ConfirmDialog } from "../../shared/ui/ConfirmDialog";
import type { Task } from "./types";
import { useTaskActions } from "./useTaskActions";

/** Asks before moving a task to the trash; the toast after it still offers Undo. `onTrashed` runs once it is moved. */
export function TrashTaskDialog({
  task,
  onClose,
  onTrashed,
}: {
  task: Pick<Task, "id" | "title" | "version">;
  onClose: () => void;
  onTrashed?: () => void;
}) {
  const { moveToTrash, busy } = useTaskActions();
  return (
    <ConfirmDialog
      open
      title="Move to trash?"
      message={`"${task.title}" moves to the trash. You can restore it from there.`}
      confirmText="Move to trash"
      busy={busy}
      onCancel={onClose}
      onConfirm={() =>
        void moveToTrash(task).then((moved) => {
          onClose();
          if (moved) onTrashed?.();
        })
      }
    />
  );
}
