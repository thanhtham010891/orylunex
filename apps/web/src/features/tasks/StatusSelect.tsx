import { CATEGORIES, type ProjectStatus, useProjects } from "../projects";
import { Icon } from "../../shared/ui/Icon";
import { STATUS_ICON, STATUS_TONE } from "./Chips";
import { STATUS_LABEL, USER_STATUSES, isOpen, statusLabel, statusText } from "./format";
import type { StatusChange, Task, TaskStatus } from "./types";
import { useTaskActions } from "./useTaskActions";

type SelectTask = Pick<
  Task,
  "id" | "type" | "status" | "status_id" | "status_info" | "version" | "blocked_by" | "project_id"
> &
  Partial<Pick<Task, "resume_on">>;

/** One choice of the status menu; `value` is "s:<status id>" for a project status, "c:<category>" otherwise. */
interface Choice {
  value: string;
  label: string;
  change: StatusChange;
  disabled: boolean;
}

/** The project's statuses, from the cached project list (the layout already loads it). */
export function useProjectStatuses(projectId: number | null): ProjectStatus[] {
  const { data: projects } = useProjects();
  return (projectId !== null && projects?.find((p) => p.id === projectId)?.statuses) || [];
}

/** The statuses the task can be set to, grouped by category: its project's statuses, or the categories in Home.
 * Runs also get the system status `skipped`; a status the user cannot pick (a missed run) is still listed. */
function choices(task: SelectTask, statuses: ProjectStatus[]): { group: string; items: Choice[] }[] {
  const allowed = USER_STATUSES[task.type];
  const blocked = isOpen(task) && task.blocked_by.open > 0;
  const off = (category: TaskStatus) => !allowed.includes(category) || (category === "done" && blocked);
  const suffix = (category: TaskStatus) => (category === "done" && blocked ? " (blocked)" : "");
  const groups: { group: string; items: Choice[] }[] = [];
  for (const category of CATEGORIES) {
    if (!allowed.includes(category)) continue;
    const own = statuses.filter((s) => s.category === category);
    const items: Choice[] = own.length
      ? own.map((s) => ({
          value: `s:${s.id}`,
          label: s.name + suffix(category),
          change: { status_id: s.id },
          disabled: off(category),
        }))
      : [
          {
            value: `c:${category}`,
            label: STATUS_LABEL[category] + suffix(category),
            change: { status: category },
            disabled: off(category),
          },
        ];
    groups.push({ group: STATUS_LABEL[category], items });
  }
  const system = (["skipped", "missed"] as const).filter((s) => allowed.includes(s) || task.status === s);
  if (system.length) {
    groups.push({
      group: "Run",
      items: system.map((s) => ({
        value: `c:${s}`,
        label: STATUS_LABEL[s],
        change: { status: s },
        disabled: !allowed.includes(s),
      })),
    });
  }
  return groups;
}

/** The task's status as a chip that opens a menu of the statuses it can take: its project's, grouped by category. */
export function StatusSelect({ task }: { task: SelectTask }) {
  const { changeStatus, busy } = useTaskActions();
  const statuses = useProjectStatuses(task.project_id);
  const blocked = isOpen(task) && task.blocked_by.open > 0;
  const groups = choices(task, statuses);
  const current = task.status_info ? `s:${task.status_info.id}` : `c:${task.status}`;
  const all = groups.flatMap((g) => g.items);

  return (
    <label
      className={`chip relative cursor-pointer pr-1.5 focus-within:ring-2 focus-within:ring-primary/40 hover:border-line-strong ${STATUS_TONE[task.status]}`}
      title={
        blocked
          ? `Blocked: ${task.blocked_by.open} unfinished task${task.blocked_by.open === 1 ? "" : "s"} must be done first`
          : "Change status"
      }
    >
      <Icon name={STATUS_ICON[task.status]} className="size-3" />
      {statusText(task)}
      <Icon name="chevronRight" className="size-3 rotate-90 opacity-60" />
      <select
        aria-label="Status"
        className="absolute inset-0 cursor-pointer appearance-none opacity-0 disabled:cursor-wait"
        value={all.some((c) => c.value === current) ? current : ""}
        disabled={busy}
        onChange={(e) => {
          const choice = all.find((c) => c.value === e.target.value);
          if (choice) void changeStatus(task, choice.change);
        }}
      >
        {!all.some((c) => c.value === current) && <option value="">{statusLabel(task)}</option>}
        {groups.map((g) => (
          <optgroup key={g.group} label={g.group}>
            {g.items.map((c) => (
              <option key={c.value} value={c.value} disabled={c.disabled}>
                {c.label}
              </option>
            ))}
          </optgroup>
        ))}
      </select>
    </label>
  );
}
