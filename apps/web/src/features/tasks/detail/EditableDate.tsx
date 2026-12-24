import { useState } from "react";
import { Icon } from "../../../shared/ui/Icon";
import { useActionToast } from "../../../shared/ui/Toast";
import { useEditTask } from "../api";
import { DueChip } from "../Chips";
import { DateTimeInputs } from "../form/DateTimeInputs";
import { taskInput, taskValues, validate } from "../form/taskFormValues";
import { dueLabel, formatDayTime, isMilestone, isRun } from "../format";
import type { DueMove, Task } from "../types";

type Field = "start" | "due";

function nameOf(task: Task, field: Field) {
  if (field === "start") return "Start date";
  return isMilestone(task) ? "Date" : "Due date";
}

/** The date and time inputs in place of the date. `task` stays the one shown when the edit began: its version makes a
 * change saved by someone else in the meantime a conflict, which loads the latest task and says so. */
function DateEditor({
  task,
  field,
  onClose,
  onDueMoved,
}: {
  task: Task;
  field: Field;
  onClose: () => void;
  onDueMoved?: (move: DueMove) => void;
}) {
  const edit = useEditTask();
  const { run } = useActionToast();
  const [values, setValues] = useState(() => taskValues(task, task.type));
  const [error, setError] = useState("");
  const name = nameOf(task, field);
  const id = `edit-${field}`;

  async function save(next: typeof values) {
    const found = validate(next);
    const problem = found.start ?? found.due;
    if (problem) return setError(problem);
    const input = taskInput(next, false);
    const data =
      field === "start"
        ? { start_date: input.start_date, start_time: input.start_time }
        : { due: input.due, due_time: input.due_time };
    const cleared = !next[field];
    const saved = await run(
      () => edit.mutateAsync({ id: task.id, version: task.version, data }),
      `${name} ${cleared ? "cleared" : "saved"}`,
    );
    onClose();
    if (saved && field === "due" && task.due && input.due && input.due !== task.due)
      onDueMoved?.({ from: task.due, to: input.due });
  }

  return (
    <form
      noValidate
      aria-label={`Edit ${name.toLowerCase()}`}
      className="flex w-full flex-col gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        void save(values);
      }}
    >
      <label htmlFor={id} className="sr-only">
        {name}
      </label>
      <DateTimeInputs
        id={id}
        what={name}
        autoFocus
        onEscape={onClose}
        date={values[field]}
        time={field === "start" ? values.startTime : values.dueTime}
        invalid={!!error}
        onDate={(date) => {
          setValues({ ...values, [field]: date });
          setError("");
        }}
        onTime={(time) => {
          setValues({ ...values, [field === "start" ? "startTime" : "dueTime"]: time });
          setError("");
        }}
      />
      {error && (
        <p id={`${id}-error`} role="alert" className="field-error">
          {error}
        </p>
      )}
      <div className="flex flex-wrap gap-1.5">
        <button type="submit" className="btn btn-sm btn-primary px-2" disabled={edit.isPending}>
          Save
        </button>
        <button type="button" className="btn btn-sm px-2" onClick={onClose}>
          Cancel
        </button>
        {task[field === "start" ? "start_date" : "due"] && !(field === "due" && isMilestone(task)) && (
          <button
            type="button"
            className="btn btn-sm btn-ghost px-2"
            disabled={edit.isPending}
            onClick={() => void save({ ...values, [field]: "" })}
          >
            Clear
          </button>
        )}
      </div>
    </form>
  );
}

/** A date of the task: a button that opens its inputs in place. The dates of a run belong to its schedule, so they are
 * only shown. */
export function EditableDate({
  task,
  field,
  onDueMoved,
}: {
  task: Task;
  field: Field;
  onDueMoved?: (move: DueMove) => void;
}) {
  const [edited, setEdited] = useState<Task | null>(null);
  // After an edit the focus returns to the button, which is new on the page.
  const [focus, setFocus] = useState(false);
  const start = task.start_date && formatDayTime(task.start_date, task.start_time);
  const text = field === "start" ? start : dueLabel(task)?.text;
  const chip = field === "due" ? <DueChip task={task} /> : <span className="chip">{start}</span>;

  if (isRun(task)) return text ? chip : <span className="text-muted">None</span>;
  if (edited)
    return (
      <DateEditor
        task={edited}
        field={field}
        onDueMoved={onDueMoved}
        onClose={() => {
          setFocus(true);
          setEdited(null);
        }}
      />
    );
  const name = nameOf(task, field).toLowerCase();
  return (
    <button
      type="button"
      autoFocus={focus}
      title={`Change ${name}`}
      aria-label={text ? `Change ${name}: ${text}` : `None. Set ${name}`}
      className="group flex max-w-full cursor-pointer items-center gap-1.5 rounded-full text-left text-muted hover:text-fg"
      onClick={() => setEdited(task)}
    >
      {text ? chip : "None"}
      <Icon name="edit" className="size-3 opacity-60 group-hover:opacity-100" />
    </button>
  );
}
