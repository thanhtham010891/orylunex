import { PanelHead } from "../../../shared/ui/PanelHead";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { LIMITS, tooLong } from "../../../shared/api/limits";
import type { TextFiles } from "../../../shared/lib/fileLinks";
import { parseTags } from "../../../shared/lib/format";
import { BackLink, PageHeader } from "../../../shared/ui/Feedback";
import { Field, FormActions, FormAlert } from "../../../shared/ui/FormFields";
import { MarkdownField } from "../../../shared/ui/MarkdownField";
import { useToast } from "../../../shared/ui/Toast";
import { useVersionedForm } from "../../../shared/ui/useVersionedForm";
import { useProjects } from "../../projects";
import { useSaveTask } from "../api";
import { useMentionOptions } from "../mentions";
import type { DueMove, Task, TaskType } from "../types";
import { DateTimeInputs } from "./DateTimeInputs";
import { PriorityField } from "./PriorityField";
import { TagsField } from "./TagsField";
import {
  conflictRows,
  type Errors,
  FIELD_ORDER,
  type TaskValues,
  taskInput,
  taskValues,
  validate,
} from "./taskFormValues";

/** The form that creates a task or a milestone, or edits a task, a milestone or a run of a schedule. */
export function TaskForm({
  task,
  presetProject,
  presetType,
  files,
}: {
  task: Task | null;
  presetProject: number | null;
  presetType: TaskType;
  /** The files of the task, which its description can name; none before it is created. */
  files?: TextFiles;
}) {
  const editing = task !== null;
  const type: TaskType = task?.type ?? presetType;
  const milestone = type === "milestone";
  // The dates of a run belong to its schedule: they are shown on the run, not edited here.
  const run = type === "schedule" ? task?.schedule : null;
  const noun = milestone ? "milestone" : run ? "run" : "task";
  const navigate = useNavigate();
  const toast = useToast();
  const save = useSaveTask();
  const { data: projects = [] } = useProjects();
  const [errors, setErrors] = useState<Errors>({});

  const form = useVersionedForm({
    saved: task,
    valuesOf: (saved: Task | null) => taskValues(saved, type, presetProject),
    what: noun,
    save: (base, values: TaskValues) => save.mutateAsync({ base, data: taskInput(values, !editing) }),
    busy: save.isPending,
    diff: (values, latest) => conflictRows(taskInput(values, !editing), latest, projects),
    onSaved: (saved) => {
      toast(editing ? "Changes saved" : milestone ? "Milestone created" : "Task created");
      // The task's page offers to move what follows it.
      const [from, to] = [task?.due, saved.due];
      const dueMoved: DueMove | undefined = from && to && from !== to ? { from, to } : undefined;
      void navigate(`/tasks/${saved.id}`, { replace: editing, state: dueMoved && { dueMoved } });
    },
    onReload: () => setErrors({}),
  });
  const { values, set } = form;
  const mentions = useMentionOptions(Number(values.projectId) || null);
  const cancelHref = editing ? `/tasks/${task.id}` : presetProject ? `/projects/${presetProject}/tasks` : "/";

  /** Changes some values and clears the errors they may have fixed. */
  function change(patch: Partial<TaskValues>, cleared: (keyof Errors)[]) {
    set(patch);
    if (cleared.some((field) => errors[field]))
      setErrors({ ...errors, ...Object.fromEntries(cleared.map((f) => [f, undefined])) });
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    if (files?.adding) return;
    const found = validate(values);
    setErrors(found);
    if (Object.keys(found).length) {
      document.getElementById(FIELD_ORDER.find((f) => found[f]) ?? "title")?.focus();
      return;
    }
    await form.submit();
  }

  return (
    <>
      <PageHeader
        back={<BackLink to={cancelHref}>{editing ? "Back to task" : "Back"}</BackLink>}
        title={editing ? `Edit ${noun}` : `New ${noun}`}
        subtitle={
          editing
            ? run
              ? `Run #${run.run_no}`
              : `Task #${task.id}`
            : milestone
              ? "A point in time that other work leads to."
              : undefined
        }
      />

      <form
        noValidate
        aria-label={editing ? `Edit ${noun}` : `New ${noun}`}
        onSubmit={(e) => void onSubmit(e)}
        className="card grid gap-5 px-4 py-5"
      >
        <PanelHead padded icon="edit" title="Details" />
        <FormAlert message={form.error} />
        {run && (
          <p className="rounded-lg border border-info/30 bg-info-soft px-3 py-2.5 text-[13px] text-fg-2">
            Only this run changes.{" "}
            <Link to={`/schedules/${run.id}/edit`} className="font-medium text-primary hover:underline">
              Edit the schedule
            </Link>{" "}
            to change future runs.
          </p>
        )}

        <Field
          id="title"
          label="Title"
          required
          error={errors.title}
          counter={{ value: values.title, max: LIMITS.title }}
        >
          <input
            id="title"
            className="input"
            autoFocus={!editing}
            autoComplete="off"
            placeholder={milestone ? "e.g. Release v1" : "e.g. Prepare quarterly report"}
            maxLength={LIMITS.title}
            aria-invalid={!!errors.title}
            aria-describedby={errors.title ? "title-error" : undefined}
            value={values.title}
            onChange={(e) => change({ title: e.target.value }, e.target.value.trim() ? ["title"] : [])}
          />
        </Field>

        <Field
          id="description"
          label="Description"
          hint="Markdown: see it in Preview. A blank line starts a new paragraph. Type # to mention a task; Escape closes the list."
          error={errors.description}
          counter={{ value: values.description, max: LIMITS.description }}
        >
          {/* No maxLength: the browser would cut a pasted text without a word (validate says what to remove). */}
          <MarkdownField
            id="description"
            className="input min-h-[140px] resize-y"
            rows={6}
            placeholder="Add more details…"
            aria-invalid={!!errors.description}
            aria-describedby={errors.description ? "description-error" : undefined}
            value={values.description}
            mentions={mentions}
            files={files}
            onChange={(description) =>
              change({ description }, tooLong(description, LIMITS.description) ? [] : ["description"])
            }
          />
        </Field>

        <Field
          id="project"
          label="Project"
          hint={task?.project_id != null ? "A task stays in its project." : "Once in a project, a task stays in it."}
          // Locked, the select takes no focus: why it is locked shows at once.
          showHint={task?.project_id != null}
        >
          <select
            id="project"
            className="input md:max-w-[calc(50%-8px)]"
            value={values.projectId}
            disabled={task?.project_id != null}
            onChange={(e) => set({ projectId: e.target.value })}
          >
            <option value="">No project (Home)</option>
            {projects.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </Field>

        {!run && (
          <div className="grid gap-4 md:grid-cols-2">
            {!milestone && (
              <Field id="start" label="Start" error={errors.start} hint="Time is optional: without it, the whole day.">
                <DateTimeInputs
                  id="start"
                  what="Start"
                  date={values.start}
                  time={values.startTime}
                  invalid={!!errors.start}
                  onDate={(start) => change({ start }, ["start"])}
                  onTime={(startTime) => change({ startTime }, ["due"])}
                />
              </Field>
            )}
            <Field id="due" label={milestone ? "Date" : "Due"} required={milestone} error={errors.due}>
              <DateTimeInputs
                id="due"
                what={milestone ? "Date" : "Due"}
                date={values.due}
                time={values.dueTime}
                invalid={!!errors.due}
                onDate={(due) => change({ due }, due ? ["due"] : [])}
                onTime={(dueTime) => change({ dueTime }, ["due"])}
              />
            </Field>
          </div>
        )}

        <PriorityField value={values.priority} onChange={(priority) => set({ priority })} />

        <TagsField
          text={values.tagsText}
          tags={parseTags(values.tagsText)}
          error={errors.tags}
          onChange={(tagsText) => change({ tagsText }, ["tags"])}
        />

        <FormActions>
          <Link to={cancelHref} className="btn btn-ghost">
            Cancel
          </Link>
          <button type="submit" className="btn btn-primary" disabled={save.isPending || !!files?.adding}>
            {editing ? "Save changes" : `Create ${noun}`}
          </button>
        </FormActions>
      </form>

      {form.dialog}
    </>
  );
}
