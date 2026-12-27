import { useId, useState, type FormEvent } from "react";
import { describeError } from "../../shared/api/errors";
import { versionConflict } from "../../shared/api/http";
import { LIMITS } from "../../shared/api/limits";
import { Field, FormAlert } from "../../shared/ui/FormFields";
import { Icon } from "../../shared/ui/Icon";
import { useAddAgent, useAgents, useSetAccess } from "./api";
import { ACTOR_NAME, NAME_RULE } from "./name";
import { type Agent, type AgentWithToken, type ProjectChoice } from "./types";

/** The projects it is the PM of, a row each; "": not chosen yet. */
type Row = number | "";

const asRows = (memberships: Agent["projects"]): Row[] =>
  memberships.filter((m) => m.role === "pm").map((m) => m.project_id);

/**
 * The form that adds an agent, or changes its projects: those it is the PM of, which are what its token opens. Where it
 * is a teammate it stays one: its PM says so. Adding one ends with its token (`onAdded`). Changed projects are saved
 * against the version of the agent the form shows: if someone changed it meanwhile, the form takes the agent as it is
 * now and says so, and saving again sends the choices on top of that.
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
  /** The projects of others, sent back as they are. */
  const [helps, setHelps] = useState(agent?.projects.filter((m) => m.role !== "pm") ?? []);
  /** The version of the agent the projects shown are based on. */
  const [version, setVersion] = useState(agent?.version ?? 1);
  const [error, setError] = useState("");
  const busy = add.isPending || setAccess.isPending;
  const { data: agents } = useAgents();
  /** The other agent that is the PM of a project, if one is: a project has one at most (the save refuses a second). */
  const pmOf = (projectId: number) =>
    agents?.find((a) => a.id !== agent?.id && a.projects.some((m) => m.project_id === projectId && m.role === "pm"))
      ?.name;
  const free = (row: Row) => projects.filter((p) => p.id === row || !rows.includes(p.id));
  const chosen = rows.filter((r) => r !== "");
  const nameError = name && !ACTOR_NAME.test(name) ? NAME_RULE : "";

  async function submit(event: FormEvent) {
    event.preventDefault();
    if (!agent && (!name || nameError)) return setError(nameError || "Give it a name");
    if (chosen.length < rows.length) return setError("Choose a project on each row, or take the row away");
    setError("");
    const access = {
      projects: [
        ...chosen.map((project_id) => ({ project_id, role: "pm" as const })),
        ...helps.filter((m) => !chosen.includes(m.project_id)).map(({ project_id, role }) => ({ project_id, role })),
      ],
    };
    try {
      if (agent) onSaved?.(await setAccess.mutateAsync({ id: agent.id, access: { ...access, version } }));
      else onAdded?.(await add.mutateAsync({ name, ...access }));
    } catch (err) {
      const latest = versionConflict<Agent>(err);
      if (latest) {
        setRows(asRows(latest.projects));
        setHelps(latest.projects.filter((m) => m.role !== "pm"));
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
            placeholder="lead-bot"
            autoComplete="off"
            onChange={(e) => setName(e.target.value.trim())}
          />
        </Field>
      )}
      <fieldset className="flex flex-col gap-2">
        <legend className="label mb-1.5">Project manager of</legend>
        <p className="hint -mt-1">Its token opens these projects only. It forms the team of each.</p>
        {rows.map((row, i) => (
          <div key={i} className="flex items-center gap-2">
            <select
              aria-label="Project"
              className="input min-w-0 flex-1"
              value={row}
              onChange={(e) => setRows(rows.map((r, j) => (j === i ? Number(e.target.value) : r)))}
            >
              <option value="" disabled>
                Choose a project
              </option>
              {free(row).map((p) => (
                <option key={p.id} value={p.id} disabled={pmOf(p.id) !== undefined}>
                  {pmOf(p.id) ? `${p.name} (PM: ${pmOf(p.id)})` : p.name}
                </option>
              ))}
            </select>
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
            onClick={() => setRows([...rows, ""])}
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
