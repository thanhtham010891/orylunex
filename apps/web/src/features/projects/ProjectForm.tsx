import { PanelHead } from "../../shared/ui/PanelHead";
import { MarkdownField } from "../../shared/ui/MarkdownField";
import { useCallback, useRef, useState, type FormEvent } from "react";
import { Link, useNavigate } from "react-router";
import { ApiError } from "../../shared/api/http";
import { describeError } from "../../shared/api/errors";
import { LIMITS, tooLong } from "../../shared/api/limits";
import { Field, FormActions, FormAlert } from "../../shared/ui/FormFields";
import { useToast } from "../../shared/ui/Toast";
import { useVersionedForm } from "../../shared/ui/useVersionedForm";
import { useSaveProject } from "./api";
import {
  colorName,
  projectConflictRows,
  projectInput,
  type ProjectValues,
  projectValues,
  validateProject,
} from "./projectFormValues";
import { StatusEditor } from "./StatusEditor";
import { PROJECT_COLORS, type Project, type ProjectColor } from "./types";

/** The form that creates a project or edits one, with its statuses below when editing. A saved project's description is
 * not here: its page edits it in place. */
export function ProjectForm({ project }: { project: Project | null }) {
  const editing = project !== null;
  const navigate = useNavigate();
  const toast = useToast();
  const save = useSaveProject();
  const [nameError, setNameError] = useState("");
  const [codeError, setCodeError] = useState("");

  /** Whether the statuses below have changes of their own. A ref: a save that is under way reads the latest. */
  const statusesChanged = useRef(false);
  // Stable: an effect of the editor depends on it.
  const onStatusesChanged = useCallback((changed: boolean) => {
    statusesChanged.current = changed;
  }, []);

  const form = useVersionedForm({
    saved: project,
    valuesOf: projectValues,
    what: "project",
    save: (base, data: ProjectValues) => save.mutateAsync({ base, data: projectInput(data) }),
    busy: save.isPending,
    diff: projectConflictRows,
    onSaved: (saved) => {
      // Going to the project now would lose them.
      if (statusesChanged.current) return toast("Project updated. Its statuses are not saved yet.");
      toast(editing ? "Project updated" : "Project created");
      void navigate(`/projects/${saved.id}`, { replace: editing });
    },
    onError: (err) => {
      if (!(err instanceof ApiError && err.code === "duplicate_name")) return false;
      if (err.body?.field === "code") {
        setCodeError("Another project has this code. Choose another code.");
        document.getElementById("code")?.focus();
        return true;
      }
      setNameError(describeError(err));
      document.getElementById("name")?.focus();
      return true;
    },
    onReload: () => {
      setNameError("");
      setCodeError("");
    },
  });
  const { values, set } = form;
  const cancelHref = editing ? `/projects/${project.id}` : "/";
  const description = values.description ?? "";
  const descriptionError = tooLong(description, LIMITS.projectDescription);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    const found = validateProject(values, editing);
    setNameError(found.name ?? "");
    setCodeError(found.code ?? "");
    if (found.name || found.code) {
      document.getElementById(found.name ? "name" : "code")?.focus();
      return;
    }
    if (descriptionError) {
      document.getElementById("project-description")?.focus();
      return;
    }
    await form.submit();
  }

  return (
    <>
      <form
        noValidate
        aria-label={editing ? "Project settings" : "New project"}
        onSubmit={(e) => void onSubmit(e)}
        className="card grid gap-5 px-4 py-5"
      >
        <PanelHead padded icon="edit" title="Details" />
        <FormAlert message={form.error} />

        <Field
          id="name"
          label="Name"
          required
          error={nameError}
          counter={{ value: values.name, max: LIMITS.projectName }}
        >
          <input
            id="name"
            className="input"
            autoFocus={!editing}
            autoComplete="off"
            placeholder="e.g. Website redesign"
            maxLength={LIMITS.projectName}
            aria-invalid={!!nameError}
            aria-describedby={nameError ? "name-error" : undefined}
            value={values.name}
            onChange={(e) => {
              set({ name: e.target.value });
              if (nameError) setNameError("");
            }}
          />
        </Field>

        <Field
          id="code"
          label="Code"
          required={editing}
          hint={
            editing
              ? "How agents name this project."
              : "How agents name this project. Leave it empty to make one from the name."
          }
          error={codeError}
        >
          <input
            id="code"
            className="input font-mono uppercase"
            autoComplete="off"
            spellCheck={false}
            placeholder="e.g. WEB"
            maxLength={LIMITS.projectCode}
            aria-invalid={!!codeError}
            aria-describedby={codeError ? "code-error" : undefined}
            value={values.code}
            onChange={(e) => {
              set({ code: e.target.value.toUpperCase() });
              if (codeError) setCodeError("");
            }}
          />
        </Field>

        {!editing && (
          <Field
            id="project-description"
            label="Description"
            hint="Markdown: see it in Preview. A blank line starts a new paragraph."
            error={descriptionError}
            counter={{ value: description, max: LIMITS.projectDescription }}
          >
            {/* No maxLength: the browser would cut a pasted text without a word (the error says what to remove). */}
            <MarkdownField
              id="project-description"
              className="input min-h-[110px] resize-y"
              rows={4}
              placeholder="What is this project about?"
              aria-invalid={!!descriptionError}
              aria-describedby={descriptionError ? "project-description-error" : undefined}
              value={description}
              onChange={(text) => set({ description: text })}
            />
          </Field>
        )}

        <div className="flex flex-col gap-1.5">
          <span id="color-label" className="label">
            Color
          </span>
          <div role="radiogroup" aria-labelledby="color-label" className="flex flex-wrap gap-2.5">
            {(Object.entries(PROJECT_COLORS) as [ProjectColor, string][]).map(([key, hex]) => (
              <label key={key} className="relative cursor-pointer" title={colorName(key)}>
                <input
                  type="radio"
                  name="color"
                  value={key}
                  aria-label={key}
                  checked={values.color === key}
                  onChange={() => set({ color: key })}
                  className="peer sr-only"
                />
                <span
                  aria-hidden="true"
                  className="block size-8 rounded-full transition peer-checked:ring-2 peer-checked:ring-fg peer-checked:ring-offset-3 peer-checked:ring-offset-surface peer-focus-visible:ring-2 peer-focus-visible:ring-primary peer-focus-visible:ring-offset-3 hover:scale-110"
                  style={{ background: hex }}
                />
              </label>
            ))}
          </div>
        </div>

        <FormActions>
          <Link to={cancelHref} className="btn btn-ghost">
            Cancel
          </Link>
          <button type="submit" className="btn btn-primary" disabled={save.isPending}>
            {editing ? "Save changes" : "Create project"}
          </button>
        </FormActions>
      </form>

      {editing && (
        // Follows the saved statuses while they are not being edited, and never drops an unsaved change.
        <StatusEditor project={project} onChanged={onStatusesChanged} />
      )}

      {form.dialog}
    </>
  );
}
