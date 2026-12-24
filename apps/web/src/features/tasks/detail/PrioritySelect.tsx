import { Icon } from "../../../shared/ui/Icon";
import { useActionToast } from "../../../shared/ui/Toast";
import { useEditTask } from "../api";
import { PriorityChip } from "../Chips";
import { PRIORITY_LABEL } from "../format";
import type { Priority, Task } from "../types";

const PRIORITIES: Priority[] = ["high", "medium", "low"];

/** The task's priority as a chip that opens a menu of the others; choosing one saves it. */
export function PrioritySelect({ task }: { task: Pick<Task, "id" | "version" | "priority"> }) {
  const edit = useEditTask();
  const { run } = useActionToast();
  return (
    <label
      title="Change priority"
      className="relative flex cursor-pointer rounded-full focus-within:ring-2 focus-within:ring-primary/40 [&>.chip]:hover:border-line-strong"
    >
      <PriorityChip priority={task.priority}>
        <Icon name="chevronRight" className="size-3 rotate-90 opacity-60" />
      </PriorityChip>
      <select
        aria-label="Priority"
        className="absolute inset-0 cursor-pointer appearance-none opacity-0 disabled:cursor-wait"
        value={task.priority}
        disabled={edit.isPending}
        onChange={(e) => {
          const priority = PRIORITIES.find((p) => p === e.target.value);
          if (priority)
            void run(
              () => edit.mutateAsync({ id: task.id, version: task.version, data: { priority } }),
              `Priority: ${PRIORITY_LABEL[priority]}`,
            );
        }}
      >
        {PRIORITIES.map((p) => (
          <option key={p} value={p}>
            {PRIORITY_LABEL[p]}
          </option>
        ))}
      </select>
    </label>
  );
}
