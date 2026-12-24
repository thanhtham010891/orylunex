import { useActionToast } from "../../shared/ui/Toast";
import { useRestoreTask, useSetTaskStatus, useTrashTask } from "./api";
import { isDone, statusLabel } from "./format";
import type { StatusChange, Task } from "./types";

/**
 * Tasks whose status change is on its way, until the lists show its result (the mutation waits for them). A
 * second click, or `x`, in that time would send the version the first change replaced, and be refused as changed
 * elsewhere: it is dropped. Shared by every row and page, which each have their own copy of the hook.
 */
const changing = new Set<number>();

async function once(id: number, action: () => Promise<boolean>): Promise<boolean> {
  if (changing.has(id)) return false;
  changing.add(id);
  try {
    return await action();
  } finally {
    changing.delete(id);
  }
}

/** Task actions shared by list and detail pages, with toasts (and undo for deletion). */
export function useTaskActions() {
  const { toast, fail, run } = useActionToast();
  const setStatus = useSetTaskStatus();
  const trash = useTrashTask();
  const restore = useRestoreTask();

  /** Changes the task's status; `message` is the toast shown on success. */
  async function changeStatus(task: Pick<Task, "id" | "version">, change: StatusChange, message?: string) {
    return once(task.id, () =>
      run(
        () => setStatus.mutateAsync({ id: task.id, version: task.version, change }),
        (saved) => message ?? `Status: ${statusLabel(saved)}`,
      ),
    );
  }

  /**
   * Marks the task done, or open again. The toast offers to undo marking it done, back to the status it had, since the
   * task often leaves the list it was in. Not for a run (done makes the next one, which reopening keeps) nor a pending
   * task (its resume date would be lost).
   */
  function toggleDone(task: Pick<Task, "id" | "status" | "status_id" | "version" | "schedule">) {
    if (isDone(task)) return changeStatus(task, { status: "open" }, "Reopened");
    const back: StatusChange | null =
      task.schedule || !["open", "in_progress"].includes(task.status)
        ? null
        : task.status_id
          ? { status_id: task.status_id }
          : { status: task.status };
    return once(task.id, async () => {
      let saved: Task;
      try {
        saved = await setStatus.mutateAsync({ id: task.id, version: task.version, change: { status: "done" } });
      } catch (err) {
        fail(err);
        return false;
      }
      toast(
        "Marked as done",
        back ? { action: { label: "Undo", onClick: () => void changeStatus(saved, back, "Reopened") } } : undefined,
      );
      return true;
    });
  }

  /** Skips a run of a schedule; its schedule creates the next one. */
  function skip(task: Pick<Task, "id" | "version">) {
    return once(task.id, () =>
      run(
        () => setStatus.mutateAsync({ id: task.id, version: task.version, change: { status: "skipped" } }),
        "Run skipped",
      ),
    );
  }

  /** Moves the task to the trash and offers an Undo button. */
  async function moveToTrash(task: Pick<Task, "id" | "title" | "version">) {
    try {
      await trash.mutateAsync({ id: task.id, version: task.version });
    } catch (err) {
      fail(err);
      return false;
    }
    toast(`"${task.title}" moved to trash`, {
      action: {
        label: "Undo",
        onClick: () => void run(() => restore.mutateAsync(task.id), "Task restored"),
      },
    });
    return true;
  }

  return { changeStatus, toggleDone, skip, moveToTrash, busy: setStatus.isPending || trash.isPending };
}
