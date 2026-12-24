import { useId, useState, type FormEvent } from "react";
import { describeError } from "../../shared/api/errors";
import { versionConflict } from "../../shared/api/http";
import { LIMITS } from "../../shared/api/limits";
import { Field, FormAlert } from "../../shared/ui/FormFields";
import { Icon } from "../../shared/ui/Icon";
import { useAddAgent, useAgents, useSetAccess } from "./api";
import { type Agent, type AgentWithToken, type ProjectChoice, type Role, ROLES } from "./types";

/** One word, starting with a letter: the API's rule for an actor's name (actors/models.py). */
const NAME = /^[A-Za-z][A-Za-z0-9_.-]{0,39}$/;

interface Row {
  project_id: number | "";
  role: Role;
  /** What it does there (frontend, qa…): free text, "" for none. */
  specialty: string;
}

const asRows = (memberships: Agent["projects"]): Row[] =>
  memberships.map((m) => ({ project_id: m.project_id, role: m.role, specialty: m.specialty ?? "" }));

/**
 * The form that adds an agent, or changes its projects: the projects it is a member of and its role in each; it
 * reaches those only. Adding one ends with its token (`onAdded`). Changed memberships
 * are saved against the version of the agent the form shows: if someone changed it meanwhile, the form takes the
 * agent as it is now and says so, and saving again sends the choices on top of that.
 */
export function AgentForm({
  agent,
  projects,
  onAdded,
  onSaved,
  onCancel,
}: {
  agent?: Agent;
  projects: ProjectChoice[];
  onAdded?: (made: AgentWithToken) => void;
  onSaved?: (agent: Agent) => void;
  onCancel: () => void;
}) {
  const id = useId();
  const add = useAddAgent();
  const setAccess = useSetAccess();
  const [name, setName] = useState("");
  const [rows, setRows] = useState<Row[]>(asRows(agent?.projects ?? []));
  /** The version of the agent the roles shown are based on. */
  const [version, setVersion] = useState(agent?.version ?? 1);
  const [error, setError] = useState("");
  const busy = add.isPending || setAccess.isPending;
  const { data: agents } = useAgents();
  /** The other agent that is the PM of a project, if one is: a project has one at most (the save refuses a second). */
  const pmOf = (projectId: number | "") =>
    agents?.find((a) => a.id !== agent?.id && a.projects.some((m) => m.project_id === projectId && m.role === "pm"));
  const free = (row: Row) =>
    projects.filter((p) => p.id === row.project_id || !rows.some((r) => r.project_id === p.id));
  const roles = rows
    .filter((r): r is Row & { project_id: number } => r.project_id !== "")
    .map((r) => ({ project_id: r.project_id, role: r.role, specialty: r.specialty.trim() || null }));
  const nameError =
    name && !NAME.test(name) ? "One word of letters, digits, '_', '.' or '-', starting with a letter" : "";

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!agent && (!name || nameError)) return setError(nameError || "Give it a name");
    if (roles.length < rows.length) return setError("Choose a project on each row, or take the row away");
    setError("");
    const access = { projects: roles };
    try {
      if (agent) onSaved?.(await setAccess.mutateAsync({ id: agent.id, access: { ...access, version } }));
      else onAdded?.(await add.mutateAsync({ name, ...access }));
    } catch (err) {
      const latest = versionConflict<Agent>(err);
      if (latest) {
        setRows(asRows(latest.projects));
        setVersion(latest.version);
      }
      setError(describeError(err));
    }
  }

  return (
    <form
      onSubmit={(e) => void submit(e)}
      className="flex flex-col gap-4"
      aria-label={agent ? `Projects of ${agent.name}` : "New agent"}
    >
      {!agent && (
        <Field
          id={`${id}-name`}
          label="Name"
          required
          error={nameError}
          hint="Shown on its tasks and in the history, as @name"
        >
          <input
            id={`${id}-name`}
            className="input"
            value={name}
            maxLength={LIMITS.actorName}
            placeholder="dev-bot"
            autoComplete="off"
            onChange={(e) => setName(e.target.value.trim())}
          />
        </Field>
      )}
      <fieldset className="flex flex-col gap-2">
        <legend className="label mb-1.5">Projects</legend>
        <p className="hint -mt-1">
          It reaches these projects only, with a role in each. With none, it reaches nothing.
        </p>
        {rows.map((row, i) => (
          <div key={i} className="flex flex-wrap items-center gap-2 max-sm:border-b max-sm:border-line max-sm:pb-2">
            <select
              aria-label="Project"
              className="input min-w-0 flex-1 max-sm:basis-full"
              value={row.project_id}
              onChange={(e) =>
                setRows(rows.map((r, j) => (j === i ? { ...r, project_id: Number(e.target.value) } : r)))
              }
            >
              <option value="" disabled>
                Choose a project
              </option>
              {free(row).map((p) => (
                <option key={p.id} value={p.id}>
                  {p.name}
                </option>
              ))}
            </select>
            <select
              aria-label="Role in the project"
              className="input min-w-0 sm:w-40 sm:shrink-0 max-sm:flex-1"
              value={row.role}
              onChange={(e) => setRows(rows.map((r, j) => (j === i ? { ...r, role: e.target.value as Role } : r)))}
            >
              {ROLES.map((r) => (
                <option key={r.value} value={r.value} title={r.does}>
                  {r.label}
                </option>
              ))}
            </select>
            <input
              aria-label="Specialty in the project"
              className="input min-w-0 sm:w-32 sm:shrink-0 max-sm:flex-1"
              placeholder="Specialty"
              title="What it does there, as the Brief names it: frontend, qa… (optional)"
              maxLength={LIMITS.specialty}
              value={row.specialty}
              onChange={(e) => setRows(rows.map((r, j) => (j === i ? { ...r, specialty: e.target.value } : r)))}
            />
            {pmOf(row.project_id) && <p className="hint order-last basis-full">PM: {pmOf(row.project_id)?.name}</p>}
            <button
              type="button"
              className="btn btn-icon btn-quiet-danger shrink-0"
              aria-label="Take it out of this project"
              title="Take it out of this project"
              onClick={() => setRows(rows.filter((_, j) => j !== i))}
            >
              <Icon name="x" className="size-4" />
            </button>
          </div>
        ))}
        <div>
          <button
            type="button"
            className="btn btn-sm"
            disabled={rows.length >= projects.length}
            onClick={() => setRows([...rows, { project_id: "", role: "developer", specialty: "" }])}
          >
            <Icon name="plus" className="size-3.5" />
            Add a project
          </button>
        </div>
      </fieldset>
      <FormAlert message={error} />
      <div className="flex justify-end gap-2">
        <button type="button" className="btn" onClick={onCancel}>
          Cancel
        </button>
        <button type="submit" className="btn btn-primary" disabled={busy}>
          {agent ? "Save projects" : "Add agent"}
        </button>
      </div>
    </form>
  );
}
