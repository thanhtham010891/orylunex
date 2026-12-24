import { useActionToast } from "../../../shared/ui/Toast";
import { useActors, useEditTask } from "../api";
import type { Task } from "../types";

/** Who the task is assigned to, chosen among the active people and the agents; choosing saves it. */
export function AssigneeSelect({ task }: { task: Pick<Task, "id" | "version" | "assignee"> }) {
  const edit = useEditTask();
  const actors = useActors();
  const { run } = useActionToast();
  const current = task.assignee;
  // The assignee is offered even before the list arrives, or if it failed.
  const options = actors.data?.filter((a) => !a.disabled || a.id === current?.id) ?? (current ? [current] : []);
  return (
    <select
      aria-label="Assignee"
      className="input h-7 w-auto max-w-full py-0 text-[13px]"
      value={current?.id ?? ""}
      disabled={edit.isPending}
      onChange={(e) => {
        const id = e.target.value ? Number(e.target.value) : null;
        const name = options.find((a) => a.id === id)?.name;
        void run(
          () => edit.mutateAsync({ id: task.id, version: task.version, data: { assignee_id: id } }),
          name ? `Assigned to ${name}` : "Assigned to nobody",
        );
      }}
    >
      <option value="">Nobody</option>
      {options.map((a) => (
        <option key={a.id} value={a.id}>
          {a.name}
        </option>
      ))}
    </select>
  );
}
