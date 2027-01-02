import { useCallback, useRef, useState } from "react";
import { LIMITS } from "../../../shared/api/limits";
import { parseTags, plural } from "../../../shared/lib/format";
import { ConfirmDialog } from "../../../shared/ui/ConfirmDialog";
import { Icon } from "../../../shared/ui/Icon";
import { useActionToast } from "../../../shared/ui/Toast";
import { useProjects } from "../../projects";
import { useBulkTasks, useLoadedTask, useTags } from "../api";
import { QuickDates } from "../form/QuickDates";
import { TagSuggestions } from "../form/TagSuggestions";
import { AssigneeChoice } from "./AssigneeChoice";
import { tagsOf, tagsProblem } from "./bulkTags";
import { PRIORITY_LABEL, STATUS_LABEL, isRun } from "../format";
import type { BulkChanges, Priority, Task } from "../types";

const STATUSES = ["open", "in_progress", "pending", "done"] as const;
const PRIORITIES: Priority[] = ["high", "medium", "low"];

type Asking = "due" | "tags" | "trash" | null;

/** What the selects hold until Apply: a choice is not a change, so moving through a select's options with the arrow
 * keys (which changes it at each press in some browsers) changes no task. */
type Choice = Pick<BulkChanges, "status" | "priority" | "project_id" | "assignee_id">;

/**
 * What can be done to the selected tasks at once: all of them change,
 * or none. `home`: the tasks can be filed in a project. `onTrashed` runs once they are in the trash.
 */
export function BulkBar({
  tasks,
  left = 0,
  home,
  onClear,
  onTrashed,
}: {
  tasks: Task[];
  /** How many were selected and are no longer in the list. */
  left?: number;
  home: boolean;
  onClear: () => void;
  onTrashed: () => void;
}) {
  const bulk = useBulkTasks();
  const loaded = useLoadedTask();
  // The versions loaded last: on the board, `tasks` can be older than what its columns fetched since.
  const latest = () => tasks.map((t) => loaded(t.id) ?? t);
  const { run } = useActionToast();
  const { data: projects = [] } = useProjects();
  const [asking, setAsking] = useState<Asking>(null);
  const [choice, setChoice] = useState<Choice>({});
  const assign = useCallback((assignee_id?: number | null) => setChoice((c) => ({ ...c, assignee_id })), []);
  const chosen = Object.values(choice).some((v) => v !== undefined);
  const [due, setDue] = useState("");
  const [tags, setTags] = useState({ add: "", remove: "" });
  const addInput = useRef<HTMLInputElement>(null);
  const removeInput = useRef<HTMLInputElement>(null);
  const inUse = useTags().data ?? [];
  const count = plural(tasks.length, "task");
  const runs = tasks.some(isRun);
  // The API changes at most this many at once: past it, every action would be refused.
  const over = tasks.length - LIMITS.bulkTasks;
  const off = bulk.busy || over > 0;

  const change = (changes: BulkChanges) =>
    run(() => bulk.update.mutateAsync({ tasks: latest(), changes }), `Changed ${count}`).then((saved) => {
      if (saved) setAsking(null);
      return saved;
    });

  const apply = () =>
    void change(choice).then((saved) => {
      if (saved) setChoice({});
    });

  async function trash() {
    const ids = tasks.map((t) => t.id);
    const moved = await run(() => bulk.trash.mutateAsync(latest()), `${count} moved to trash`, {
      action: {
        label: "Undo",
        onClick: () => void run(() => bulk.restore.mutateAsync(ids), `${plural(ids.length, "task")} restored`),
      },
    });
    setAsking(null);
    if (moved) onTrashed();
  }

  const added = parseTags(tags.add);
  const removed = parseTags(tags.remove);
  const tagProblem = tagsProblem(added, removed);

  return (
    <div
      role="toolbar"
      aria-label="Selected tasks"
      className="card fixed inset-x-0 bottom-4 z-40 mx-auto flex w-fit max-w-[calc(100vw-32px)] flex-wrap items-center gap-2 px-3 py-2 shadow-lg"
    >
      <span role="status" className="text-sm font-medium tabular-nums">
        {tasks.length} selected{left > 0 && `, ${left} left the list`}
      </span>
      {over > 0 && (
        <span role="status" className="text-sm text-danger">
          At most {LIMITS.bulkTasks} tasks at once: unselect {over}.
        </span>
      )}
      <select
        aria-label="Set status"
        className="input h-8 w-auto py-0 text-sm"
        value={choice.status ?? ""}
        disabled={off}
        onChange={(e) => setChoice({ ...choice, status: e.target.value as (typeof STATUSES)[number] })}
      >
        <option value="" disabled>
          Status…
        </option>
        {STATUSES.map((s) => (
          <option key={s} value={s}>
            {STATUS_LABEL[s]}
          </option>
        ))}
      </select>
      <select
        aria-label="Set priority"
        className="input h-8 w-auto py-0 text-sm"
        value={choice.priority ?? ""}
        disabled={off}
        onChange={(e) => setChoice({ ...choice, priority: e.target.value as Priority })}
      >
        <option value="" disabled>
          Priority…
        </option>
        {PRIORITIES.map((p) => (
          <option key={p} value={p}>
            {PRIORITY_LABEL[p]}
          </option>
        ))}
      </select>
      <AssigneeChoice tasks={tasks} value={choice.assignee_id} disabled={off} onChoose={assign} />
      {home && projects.length > 0 && (
        <select
          aria-label="Move to project"
          className="input h-8 w-auto py-0 text-sm"
          value={choice.project_id ?? ""}
          disabled={off}
          onChange={(e) => setChoice({ ...choice, project_id: Number(e.target.value) })}
        >
          <option value="" disabled>
            Project…
          </option>
          {projects.map((p) => (
            <option key={p.id} value={p.id}>
              {p.name}
            </option>
          ))}
        </select>
      )}
      {chosen && (
        <>
          <button type="button" className="btn btn-primary btn-sm" disabled={off} onClick={apply}>
            Apply
          </button>
          <button type="button" className="btn btn-ghost btn-sm" disabled={bulk.busy} onClick={() => setChoice({})}>
            Reset
          </button>
        </>
      )}
      <button type="button" className="btn btn-sm" disabled={off} onClick={() => setAsking("due")}>
        Due date…
      </button>
      <button type="button" className="btn btn-sm" disabled={off} onClick={() => setAsking("tags")}>
        Tags…
      </button>
      <button
        type="button"
        className="btn btn-sm btn-ghost-danger"
        disabled={off || runs}
        title={runs ? "Runs of a schedule are skipped, not moved to the trash" : undefined}
        onClick={() => setAsking("trash")}
      >
        <Icon name="trash" className="size-4" />
        Move to trash
      </button>
      <button type="button" className="btn btn-ghost btn-icon size-8" aria-label="Clear selection" onClick={onClear}>
        <Icon name="x" className="size-4" />
      </button>

      <ConfirmDialog
        open={asking === "trash"}
        title={`Move ${count} to trash?`}
        message="They move to the trash. You can restore them from there."
        confirmText="Move to trash"
        busy={bulk.busy}
        onCancel={() => setAsking(null)}
        onConfirm={() => void trash()}
      />
      <ConfirmDialog
        open={asking === "due"}
        title={`Due date of ${count}`}
        message="The same due date for each. Leave it empty to clear their due dates."
        confirmText={due ? "Set due date" : "Clear due dates"}
        danger={false}
        busy={bulk.busy}
        onCancel={() => setAsking(null)}
        onConfirm={() => void change({ due: due || null })}
      >
        <div className="mb-5 flex flex-col gap-2">
          <input
            type="date"
            aria-label="Due date"
            className="input"
            value={due}
            min="2000-01-01"
            max="2100-12-31"
            onChange={(e) => setDue(e.target.value)}
          />
          <QuickDates what="Due" onPick={setDue} />
        </div>
      </ConfirmDialog>
      <ConfirmDialog
        open={asking === "tags"}
        title={`Tags of ${count}`}
        message="Tags separated by commas. Other tags stay as they are."
        confirmText="Change tags"
        danger={false}
        busy={bulk.busy || !!tagProblem || added.length + removed.length === 0}
        onCancel={() => setAsking(null)}
        onConfirm={() => void change({ add_tags: added, remove_tags: removed })}
      >
        <div className="mb-5 flex flex-col gap-3">
          <label className="flex flex-col gap-1 text-sm">
            Tags to add
            <input
              ref={addInput}
              className="input"
              autoComplete="off"
              value={tags.add}
              onChange={(e) => setTags({ ...tags, add: e.target.value })}
            />
          </label>
          <TagSuggestions
            text={tags.add}
            offer={inUse}
            label="Tags in use"
            input={addInput}
            onChange={(add) => setTags({ ...tags, add })}
          />
          <label className="flex flex-col gap-1 text-sm">
            Tags to remove
            <input
              ref={removeInput}
              className="input"
              autoComplete="off"
              value={tags.remove}
              onChange={(e) => setTags({ ...tags, remove: e.target.value })}
            />
          </label>
          <TagSuggestions
            text={tags.remove}
            offer={tagsOf(latest())}
            label="Tags of the selected tasks"
            whenEmpty
            input={removeInput}
            onChange={(remove) => setTags({ ...tags, remove })}
          />
          {tagProblem && <p className="text-xs text-danger">{tagProblem}</p>}
        </div>
      </ConfirmDialog>
    </div>
  );
}
