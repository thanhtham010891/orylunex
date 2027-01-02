import { useState } from "react";
import { Link } from "react-router";
import { plural } from "../../shared/lib/format";
import { ConfirmDialog } from "../../shared/ui/ConfirmDialog";
import { PanelHead } from "../../shared/ui/PanelHead";
import { useActionToast } from "../../shared/ui/Toast";
import { useBulkTasks, useEditTask } from "./api";
import { type LeftToPeople as Left, useLeftToPeople } from "./peoplesTasks";
import type { Task } from "./types";

/** How many tasks a milestone that waits names; its page has all of them. */
const NAMED = 3;

/** What the agents of a project leave to the people: nothing while there is nothing. `onGiven`: tasks went to the PM, and
 * the button that did it may be gone. */
export function LeftToPeople({ project, onGiven }: { project: number; onGiven?: () => void }) {
  const left = useLeftToPeople(project);
  if (!left?.pm || (!left.total && !left.held.length)) return null;
  return (
    <section aria-labelledby="left-to-people" className="card overflow-hidden">
      <PanelHead id="left-to-people" icon="users" title="For people" />
      <ul className="divide-y divide-line text-[13px] text-fg-2">
        {left.held.map((held) => (
          <Held key={held.milestone.id} {...held} />
        ))}
        {left.total > 0 && <Unseen pm={left.pm} left={left} onGiven={onGiven} />}
      </ul>
    </section>
  );
}

function Held({ milestone, tasks }: Left["held"][number]) {
  const more = tasks.length - NAMED;
  return (
    <li className="px-4 py-3">
      <p className="break-words">
        <TaskLink task={milestone} /> waits only for:
      </p>
      <ul className="mt-1 grid gap-1">
        {tasks.slice(0, NAMED).map((task) => (
          <li key={task.id} className="break-words">
            <span className="text-muted tabular-nums">#{task.id}</span> <TaskLink task={task} />
          </li>
        ))}
        {more > 0 && <li className="text-muted">and {more} more</li>}
      </ul>
    </li>
  );
}

const TaskLink = ({ task }: { task: { id: number; title: string } }) => (
  <Link className="font-medium text-fg hover:text-primary hover:underline" to={`/tasks/${task.id}`}>
    {task.title}
  </Link>
);

type Given = Pick<Left, "total" | "unseen"> & { pm: NonNullable<Left["pm"]> };

function Unseen({ pm, left, onGiven }: { pm: Given["pm"]; left: Left; onGiven?: () => void }) {
  const [asking, setAsking] = useState(false);
  // What was listed when the button was pressed is what is given: others may come while somebody reads.
  const [listed, setListed] = useState<Given | null>(null);
  const given = listed ?? { ...left, pm };
  const tasks = given.unseen;
  const { total } = left;
  const { update } = useBulkTasks();
  const { run } = useActionToast();
  const count = plural(tasks.length, "task");
  const give = () =>
    run(
      () => update.mutateAsync({ tasks, changes: { assignee_id: given.pm.id } }),
      `Gave ${count} to ${given.pm.name}`,
    ).then((saved) => {
      setAsking(false);
      if (saved) onGiven?.();
    });
  return (
    <li className="flex flex-wrap items-center justify-between gap-2.5 px-4 py-3">
      <p className="min-w-0 flex-1 basis-60">
        {total === 1 ? "1 task has no assignee. " : `${total} tasks have no assignee. `}
        The agents do not see {total === 1 ? "it" : "them"}.
      </p>
      <button
        type="button"
        className="btn btn-sm"
        onClick={() => {
          setListed({ ...left, pm });
          setAsking(true);
        }}
      >
        Give to {pm.name}…
      </button>
      <ConfirmDialog
        open={asking}
        title={`Give ${count} to ${given.pm.name}?`}
        message={
          given.total > tasks.length
            ? `These are the newest ${tasks.length} of ${given.total}. The PM plans them and finds who does them.`
            : "The PM plans them and finds who does them."
        }
        confirmText={`Give to ${given.pm.name}`}
        danger={false}
        busy={update.isPending}
        onCancel={() => setAsking(false)}
        onConfirm={() => void give()}
      >
        <ul aria-label="Tasks" className="mb-5 grid max-h-60 gap-1 overflow-y-auto text-[13px]">
          {tasks.map((task) => (
            <li key={task.id} className="break-words">
              <span className="text-muted tabular-nums">#{task.id}</span> {task.title}
            </li>
          ))}
        </ul>
      </ConfirmDialog>
    </li>
  );
}

/** Under the assignee of a task nobody has: that the agents of its project do not see it, and a way to give it to them. */
export function NotSeen({ task }: { task: Task }) {
  const left = useLeftToPeople(task.project?.id, task.id);
  const edit = useEditTask();
  const { run } = useActionToast();
  const pm = left?.pm;
  if (!pm || !left.unseen.some(({ id }) => id === task.id)) return null;
  const give = (button: HTMLElement) => {
    // The button goes with the line: the focus goes on from the select above it.
    button.closest("dd")?.querySelector("select")?.focus();
    return run(
      () => edit.mutateAsync({ id: task.id, version: task.version, data: { assignee_id: pm.id } }),
      `Assigned to ${pm.name}`,
    );
  };
  return (
    <p className="w-full text-muted">
      The agents do not see this task.{" "}
      <button
        type="button"
        className="font-medium text-primary hover:underline"
        disabled={edit.isPending}
        onClick={(event) => void give(event.currentTarget)}
      >
        Give to {pm.name}
      </button>
    </p>
  );
}
