import { PanelHead } from "../../shared/ui/PanelHead";
import { scoped } from "../../shared/lib/projectParam";
import { useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { LIMITS, tooLong } from "../../shared/api/limits";
import { parseTags } from "../../shared/lib/format";
import { BackLink, PageHeader } from "../../shared/ui/Feedback";
import { Field, FormActions, FormAlert } from "../../shared/ui/FormFields";
import { MarkdownField } from "../../shared/ui/MarkdownField";
import { useToast } from "../../shared/ui/Toast";
import { useVersionedForm } from "../../shared/ui/useVersionedForm";
import { useProjects } from "../projects";
import { PriorityField, TagsField, useMentionOptions } from "../tasks";
import { useSaveSchedule } from "./api";
import { RuleField } from "./rule/RuleField";
import {
  scheduleConflictRows,
  type ScheduleErrors,
  scheduleInput,
  type ScheduleValues,
  scheduleValues,
  validateSchedule,
} from "./scheduleFormValues";
import type { Schedule } from "./types";

/** The form that creates a schedule or edits one. */
export function ScheduleForm({ schedule, presetProject }: { schedule: Schedule | null; presetProject: number | null }) {
  const editing = schedule !== null;
  const navigate = useNavigate();
  const toast = useToast();
  const save = useSaveSchedule();
  const { data: projects = [] } = useProjects();
  const [errors, setErrors] = useState<ScheduleErrors>({});

  const form = useVersionedForm({
    saved: schedule,
    valuesOf: (saved: Schedule | null) => scheduleValues(saved, presetProject),
    what: "schedule",
    save: (base, values: ScheduleValues) => save.mutateAsync({ base, data: scheduleInput(values) }),
    busy: save.isPending,
    diff: scheduleConflictRows,
    onSaved: (saved) => {
      toast(editing ? "Changes saved" : "Schedule created");
      void navigate(`/schedules/${saved.id}`, { replace: editing });
    },
    onReload: () => setErrors({}),
  });
  const { values, set } = form;
  const mentions = useMentionOptions(Number(values.projectId) || null);
  const cancelHref = editing ? `/schedules/${schedule.id}` : scoped("/schedules", presetProject ?? "none");

  /** Changes some values and clears the error of the field they belong to. */
  function change(patch: Partial<ScheduleValues>, field?: keyof ScheduleErrors) {
    set(patch);
    if (field && errors[field]) setErrors({ ...errors, [field]: undefined });
  }

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    const found = validateSchedule(values);
    setErrors(found);
    if (Object.keys(found).length) {
      document.getElementById(found.title ? "title" : found.rule ? "starts_on" : "tags")?.focus();
      return;
    }
    await form.submit();
  }

  return (
    <>
      <PageHeader
        back={<BackLink to={cancelHref}>{editing ? "Back to schedule" : "Back"}</BackLink>}
        title={editing ? "Edit schedule" : "New schedule"}
        subtitle={
          editing
            ? "Changes apply to the open run and the runs after it; past runs keep what they had."
            : "Work that comes back: each run is a task of its own."
        }
      />

      <form
        noValidate
        aria-label={editing ? "Edit schedule" : "New schedule"}
        onSubmit={(e) => void onSubmit(e)}
        className="card grid gap-5 px-4 py-5"
      >
        <PanelHead padded icon="edit" title="Details" />
        <FormAlert message={form.error} />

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
            placeholder="e.g. Weekly report"
            maxLength={LIMITS.title}
            aria-invalid={!!errors.title}
            aria-describedby={errors.title ? "title-error" : undefined}
            value={values.title}
            onChange={(e) => change({ title: e.target.value }, e.target.value.trim() ? "title" : undefined)}
          />
        </Field>

        <Field
          id="description"
          label="Description"
          error={errors.description}
          counter={{ value: values.description, max: LIMITS.description }}
        >
          {/* No maxLength: the browser would cut a pasted text without a word (validate says what to remove). */}
          <MarkdownField
            id="description"
            className="input min-h-[110px] resize-y"
            rows={4}
            placeholder="What each run is about…"
            aria-invalid={!!errors.description}
            aria-describedby={errors.description ? "description-error" : undefined}
            value={values.description}
            mentions={mentions}
            onChange={(description) =>
              change({ description }, tooLong(description, LIMITS.description) ? undefined : "description")
            }
          />
        </Field>

        <RuleField
          value={values.rule}
          error={errors.rule}
          scheduleId={schedule?.id}
          onChange={(rule) => change({ rule }, "rule")}
        />

        <Field
          id="project"
          label="Project"
          hint={
            schedule?.project_id != null
              ? "A schedule stays in its project."
              : "Once in a project, a schedule stays in it."
          }
          // Locked, the select takes no focus: why it is locked shows at once.
          showHint={schedule?.project_id != null}
        >
          <select
            id="project"
            className="input"
            value={values.projectId}
            disabled={schedule?.project_id != null}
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

        <PriorityField value={values.priority} onChange={(priority) => set({ priority })} />

        <TagsField
          text={values.tagsText}
          tags={parseTags(values.tagsText)}
          error={errors.tags}
          onChange={(tagsText) => change({ tagsText }, "tags")}
        />

        <FormActions>
          <Link to={cancelHref} className="btn btn-ghost">
            Cancel
          </Link>
          <button type="submit" className="btn btn-primary" disabled={save.isPending}>
            {editing ? "Save changes" : "Create schedule"}
          </button>
        </FormActions>
      </form>

      {form.dialog}
    </>
  );
}
