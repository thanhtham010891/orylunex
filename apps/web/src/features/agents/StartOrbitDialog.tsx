import { useEffect, useId, useRef, useState } from "react";
import { describeError } from "../../shared/api/errors";
import { LIMITS } from "../../shared/api/limits";
import { blockingError } from "../../shared/api/refresh";
import { QueryError } from "../../shared/ui/Feedback";
import { FormAlert } from "../../shared/ui/FormFields";
import { useUnsavedGuard } from "../../shared/ui/useUnsavedGuard";
import { useAgents, useAgentSettings, useOrbitFile } from "./api";
import { StartAgentRow } from "./StartAgentRow";
import { StartMachine } from "./StartMachine";
import {
  defaultChoice,
  defaultDoes,
  type MachineFields,
  type StartChoice,
  storedMachine,
  storeMachine,
  teamError,
  teamOf,
} from "./startDefaults";
import type { Agent, ProjectChoice } from "./types";
import { WrittenFile } from "./WrittenFile";

const HOLDS_TOKENS =
  "This file holds the agents' new tokens: keep it as you would a password. Any earlier file of these agents stopped " +
  "working at once.";

const LEAVING = "orbit.toml is shown this once: without it, its agents need another one, with new tokens.";

/** Without an answer for this long, the dialog may be closed. */
const LONG_MS = 30_000;

/**
 * Start orbit: the file `orylunex orbit` reads on the owner's machine, for a project's agents, written by the server.
 * Orylunex runs nothing. Closing it forgets the file.
 */
export function StartOrbitDialog({
  open,
  onClose,
  projects,
  project,
}: {
  open: boolean;
  onClose: () => void;
  /** Every project: the name of this one, and the codes of an agent's other projects. */
  projects: ProjectChoice[];
  project: number;
}) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();
  // Its new tokens may be made already: closed now, the file that holds them would never be seen.
  const [held, setHeld] = useState(false);
  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);
  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      onCancel={(event) => {
        event.preventDefault();
        if (!held) onClose();
      }}
      // A browser closes it anyway at the second Escape.
      onClose={() => {
        if (open && held) ref.current?.showModal();
        else if (open) onClose();
      }}
      className="m-auto max-h-[calc(100vh-32px)] w-[min(760px,calc(100vw-32px))] overflow-auto rounded-xl border border-line bg-surface p-5 text-fg shadow-lg"
    >
      {open && (
        <StartOrbit titleId={titleId} onClose={onClose} onHeld={setHeld} projects={projects} project={project} />
      )}
    </dialog>
  );
}

function StartOrbit({
  titleId,
  onClose,
  onHeld,
  projects,
  project,
}: {
  titleId: string;
  onClose: () => void;
  onHeld: (held: boolean) => void;
  projects: ProjectChoice[];
  project: number;
}) {
  const agents = useAgents();
  const settings = useAgentSettings();
  const file = useOrbitFile();
  const [machine, setMachine] = useState<MachineFields>(() => storedMachine(project));
  const [choices, setChoices] = useState<Record<string, StartChoice>>({});
  // Until the address is edited here, an empty one is the server's; an edited one may be empty.
  const [addressEdited, setAddressEdited] = useState(false);
  const [missing, setMissing] = useState(false);
  // When the agents were read that the last file was written from: their versions are old until they are read again.
  const [usedUp, setUsedUp] = useState(0);
  const [late, setLate] = useState(false);
  const writing = file.isPending;
  const held = writing && !late;
  useEffect(() => {
    onHeld(held);
    return () => onHeld(false);
  }, [held, onHeld]);
  useEffect(() => {
    if (!writing) return;
    const timer = setTimeout(() => setLate(true), LONG_MS);
    return () => {
      clearTimeout(timer);
      setLate(false);
    };
  }, [writing]);
  const guard = useUnsavedGuard(writing || !!file.data, LEAVING);
  const team = teamOf(agents.data ?? [], project);
  const name = projects.find((p) => p.id === project)?.name ?? "";
  const served = settings.data?.mcp_url ?? "";
  const mcpUrl = addressEdited ? machine.mcp_url : machine.mcp_url || served;
  const choiceOf = (a: Agent) => choices[a.id] ?? defaultChoice(a);
  const checked = team.filter((a) => choiceOf(a).checked);
  const rereading = agents.isFetching && agents.dataUpdatedAt <= usedUp;
  const tooMany = checked.length > LIMITS.teamAgents;
  const doesOf = (a: Agent) => choiceOf(a).does ?? defaultDoes(a, project);
  const wrong = checked.length > 0 ? teamError(checked.map(doesOf)) : "";
  const codesOf = (a: Agent) =>
    a.projects
      .filter((m) => m.project_id !== project && m.role !== "viewer")
      .map((m) => projects.find((p) => p.id === m.project_id)?.code ?? `${m.project_id}`);

  // Whatever changes, the text shown goes: it would no longer be what the dialog says.
  const changed =
    <T,>(set: (value: T) => void) =>
    (value: T) => {
      file.reset();
      set(value);
    };
  const setField = changed((patch: Partial<MachineFields>) => setMachine((m) => ({ ...m, ...patch })));

  function write() {
    if (!machine.repository.trim() || !mcpUrl.trim()) return setMissing(true);
    if (checked.length === 0 || tooMany || wrong) return;
    // The server's own address is not kept: it may be another one the next time.
    storeMachine(project, { ...machine, mcp_url: mcpUrl === served ? "" : mcpUrl });
    const readAt = agents.dataUpdatedAt;
    file.mutate(
      {
        project,
        data: {
          ...machine,
          mcp_url: mcpUrl,
          merge_status: machine.merge_status.trim(),
          agents: checked.map((a) => ({ id: a.id, version: a.version, model: choiceOf(a).model, does: doesOf(a) })),
        },
      },
      { onSettled: () => setUsedUp(readAt) },
    );
  }

  return (
    <>
      <h2 id={titleId} className="mb-1.5 text-base font-semibold">
        Start orbit for {name}
      </h2>
      <p className="mb-4 text-fg-2">
        orbit.toml is what orylunex orbit reads on your machine: one command that opens a Claude Code session and a
        branch for each task, passes it on to review, test and merge, and keeps within your account's limits.
      </p>
      <fieldset disabled={writing} className="min-w-0">
        <StartMachine
          machine={{ ...machine, mcp_url: mcpUrl }}
          onChange={(patch) => {
            if (patch.mcp_url !== undefined) setAddressEdited(true);
            setField(patch);
          }}
        />
        {settings.isError && !mcpUrl && (
          <p className="mb-4 text-warning">The server's own MCP address could not be read: fill it in.</p>
        )}
        {blockingError(agents.error, agents.data) ? (
          <QueryError error={agents.error} what="The agents" compact />
        ) : !agents.data ? null : team.length === 0 ? (
          <p className="mb-4 text-fg-2">No agent of this project can be started: give one a role other than viewer.</p>
        ) : (
          <ul className="mb-4 flex flex-col gap-2" aria-label="Agents">
            {team.map((a) => (
              <StartAgentRow
                key={a.id}
                agent={a}
                choice={choiceOf(a)}
                others={codesOf(a)}
                does={doesOf(a)}
                onChange={changed((c: StartChoice) => setChoices((all) => ({ ...all, [a.id]: c })))}
              />
            ))}
          </ul>
        )}
      </fieldset>
      <p className="mb-4 text-fg-2">
        Writing the file gives these agents new tokens: any earlier file of theirs stops at once.
      </p>
      {tooMany && <FormAlert message={`One orbit.toml holds at most ${LIMITS.teamAgents} agents: uncheck some.`} />}
      {wrong && <FormAlert message={wrong} />}
      {missing && (!machine.repository.trim() || !mcpUrl.trim()) && (
        <FormAlert message="Fill in the repository folder and the MCP address to write orbit.toml." />
      )}
      {file.error && <FormAlert message={describeError(file.error)} />}
      {/* Here before it says something: only then is it read out. */}
      <p
        role="status"
        className={
          file.data || late ? "mt-4 rounded-lg border border-warning/30 bg-warning-soft px-3 py-2 text-warning" : ""
        }
      >
        {file.data && HOLDS_TOKENS}
        {!!file.data?.other_projects.length && ` So did those of ${file.data.other_projects.join(", ")}.`}
        {late && "No answer yet. Closed now, the agents may have new tokens already: then write the file again."}
      </p>
      {file.data && <WrittenFile written={file.data} />}
      {guard}
      <div className="mt-5 flex justify-end gap-2">
        <button type="button" className="btn" disabled={held} onClick={onClose}>
          Close
        </button>
        <button
          type="button"
          className="btn btn-primary"
          disabled={writing || rereading || checked.length === 0 || tooMany || !!wrong}
          onClick={write}
        >
          Write orbit.toml
        </button>
      </div>
    </>
  );
}
