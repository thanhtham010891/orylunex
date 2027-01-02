import { useEffect } from "react";
import { useTeamAgents } from "../../agents";
import { useActors } from "../api";
import type { Task } from "../types";

const NOBODY = "nobody";

/** Who the selected tasks go to (null: nobody): the active people and, when all are of one project, its agents. */
export function AssigneeChoice({
  tasks,
  value,
  disabled,
  onChoose,
}: {
  tasks: Task[];
  value: number | null | undefined;
  disabled: boolean;
  /** `undefined`: no choice any more. */
  onChoose: (assignee?: number | null) => void;
}) {
  const project = tasks[0]?.project?.id;
  const agents = useTeamAgents(tasks.every((t) => t.project?.id === project) ? project : undefined);
  const actors = useActors().data?.filter((a) => !a.disabled && (a.kind === "human" || agents?.includes(a.id)));
  // Another selection, or a change elsewhere, may leave out who was chosen: then nobody is chosen for it.
  const gone = !!value && !!actors && !actors.some((a) => a.id === value);
  useEffect(() => {
    if (gone) onChoose();
  }, [gone, onChoose]);
  return (
    <select
      aria-label="Set assignee"
      className="input h-8 w-auto max-w-40 py-0 text-sm"
      value={value === undefined || gone ? "" : (value ?? NOBODY)}
      disabled={disabled || !actors}
      onChange={(e) => onChoose(e.target.value === NOBODY ? null : Number(e.target.value))}
    >
      <option value="" disabled>
        Assignee…
      </option>
      <option value={NOBODY}>Nobody</option>
      {actors?.map((a) => (
        <option key={a.id} value={a.id}>
          {a.name}
        </option>
      ))}
    </select>
  );
}
