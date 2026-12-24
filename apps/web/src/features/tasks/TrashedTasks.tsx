import { TrashedList } from "../../shared/ui/TrashedList";
import { usePurgeTask, useRestoreTask } from "./api";
import { PriorityChip, ProjectChip } from "./Chips";
import type { Task } from "./types";

/** Tasks in the trash: each can be restored, or deleted forever after a confirmation by who may (`canPurge`). */
export function TrashedTasks({ tasks, canPurge }: { tasks: Task[]; canPurge: boolean }) {
  const restore = useRestoreTask();
  const purge = usePurgeTask();
  return (
    <TrashedList
      items={tasks}
      label="Deleted tasks"
      meta={(task) => (
        <>
          {task.project && <ProjectChip project={task.project} />}
          <PriorityChip priority={task.priority} />
        </>
      )}
      restore={restore.mutateAsync}
      restoring={restore.isPending}
      purge={
        canPurge
          ? {
              run: purge.mutateAsync,
              warning: (task) => `"${task.title}" will be permanently deleted.`,
              done: "Task deleted permanently",
            }
          : undefined
      }
    />
  );
}
