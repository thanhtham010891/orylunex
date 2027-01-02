import { PanelHead } from "../../shared/ui/PanelHead";
import { useState } from "react";
import { plural } from "../../shared/lib/format";
import { ConfirmDialog } from "../../shared/ui/ConfirmDialog";
import { blockingError } from "../../shared/api/refresh";
import { EmptyState, QueryError, SkeletonList } from "../../shared/ui/Feedback";
import { MENU_ITEM, MoreMenu } from "../../shared/ui/MoreMenu";
import { useActionToast } from "../../shared/ui/Toast";
import { AgentForm } from "./AgentForm";
import { useAgents, useNewToken, useRemoveAgent, useSetDisabled } from "./api";
import { TokenDialog } from "./TokenDialog";
import { type Agent, type AgentWithToken, type ProjectChoice, roleLabel } from "./types";

/**
 * Settings → Agents: the AI agents, each with its id and its projects; adding one, changing its projects, giving it a new
 * token, disabling or deleting it. `adding` opens the form of a new one at the top.
 */
export function AgentList({
  projects,
  adding,
  onAddingDone,
}: {
  projects: ProjectChoice[];
  adding: boolean;
  onAddingDone: () => void;
}) {
  const agents = useAgents();
  const [made, setMade] = useState<AgentWithToken | null>(null);
  if (agents.isLoading) return <SkeletonList count={2} />;
  if (blockingError(agents.error, agents.data)) return <QueryError error={agents.error} what="The agents" />;
  const all = agents.data ?? [];
  // What a PM made is changed and dismissed in its project's settings: it has no token of its own.
  const list = all.filter((a) => a.made_by_project === null);
  // One that was dismissed is in no project any more.
  const teammates = all.filter((a) => a.made_by_project !== null && a.projects.length > 0).length;
  return (
    <>
      {adding && (
        <section className="card mb-4 px-4 py-5" aria-label="Add an agent">
          <div className="mb-5">
            <PanelHead padded icon="plus" title="New agent" />
          </div>
          <AgentForm
            projects={projects}
            onCancel={onAddingDone}
            onAdded={(result) => {
              onAddingDone();
              setMade(result);
            }}
          />
        </section>
      )}
      {list.length === 0 && !adding ? (
        <EmptyState
          icon="users"
          title="No agent yet"
          message="An AI agent leads a project as its PM: it connects with its id and its token, and forms its own team."
        />
      ) : (
        <ul className="flex flex-col gap-3">
          {list.map((agent) => (
            <AgentRow key={agent.id} agent={agent} projects={projects} onToken={setMade} />
          ))}
        </ul>
      )}
      {teammates > 0 && (
        <p className="hint mt-3">
          {plural(teammates, "teammate")} made by a project manager: see Team in the settings of the project.
        </p>
      )}
      <TokenDialog made={made} onClose={() => setMade(null)} />
    </>
  );
}

function AgentRow({
  agent,
  projects,
  onToken,
}: {
  agent: Agent;
  projects: ProjectChoice[];
  onToken: (made: AgentWithToken) => void;
}) {
  const [editing, setEditing] = useState(false);
  const [asking, setAsking] = useState<"token" | "delete" | null>(null);
  const { toast, fail } = useActionToast();
  const newToken = useNewToken();
  const setDisabled = useSetDisabled();
  const remove = useRemoveAgent();
  const projectName = (id: number) => projects.find((p) => p.id === id)?.name ?? `Project ${id}`;
  const nameId = `agent-${agent.id}`;
  const leads = agent.projects.some((p) => p.role === "pm");

  return (
    <li className="card p-4" aria-labelledby={nameId}>
      <div className="flex flex-wrap items-start gap-x-3 gap-y-2">
        <div className="min-w-0 flex-1">
          <h3 id={nameId} className="flex items-center gap-2 font-semibold">
            <span className="truncate">{agent.name}</span>
            {agent.disabled && <span className="chip text-[11px] text-fg-2">Disabled</span>}
          </h3>
          <p className="font-mono text-xs text-muted">{agent.id}</p>
        </div>
        {!editing && (
          <div className="ml-auto flex items-center gap-1.5">
            <button type="button" className="btn btn-sm" onClick={() => setEditing(true)}>
              Edit projects
            </button>
            <MoreMenu label={`More actions for ${agent.name}`}>
              {/* A teammate works in the sessions of its PM: a token of its own would open nothing. */}
              {(leads || agent.projects.length === 0) && (
                <button type="button" className={MENU_ITEM} onClick={() => setAsking("token")}>
                  New token
                </button>
              )}
              <button
                type="button"
                className={MENU_ITEM}
                disabled={setDisabled.isPending}
                onClick={() => {
                  setDisabled
                    .mutateAsync({ id: agent.id, disabled: !agent.disabled, version: agent.version })
                    .then(
                      (a) => toast(a.disabled ? `${a.name} can no longer connect` : `${a.name} can connect again`),
                      fail,
                    );
                }}
              >
                {agent.disabled ? "Enable" : "Disable"}
              </button>
              <button type="button" className={`${MENU_ITEM} text-danger`} onClick={() => setAsking("delete")}>
                Delete
              </button>
            </MoreMenu>
          </div>
        )}
      </div>
      {editing ? (
        <div className="mt-4 border-t border-line pt-4">
          <AgentForm
            agent={agent}
            projects={projects}
            onCancel={() => setEditing(false)}
            onSaved={(saved) => {
              setEditing(false);
              toast(`Projects of ${saved.name} saved. They hold from its next call.`);
            }}
          />
        </div>
      ) : (
        <>
          <ul className="mt-2.5 flex flex-wrap gap-1.5" aria-label="Projects">
            {agent.projects.length === 0 && <li className="chip text-xs">In no project yet</li>}
            {agent.projects.map((p) => (
              <li key={p.project_id} className="chip text-xs">
                {roleLabel(p.role)}
                {p.specialty && ` (${p.specialty})`} in {projectName(p.project_id)}
              </li>
            ))}
          </ul>
          {!leads && (
            <p className="mt-2 text-[13px] text-fg-2">Its token opens no project: it is the project manager of none.</p>
          )}
        </>
      )}
      <ConfirmDialog
        open={asking === "token"}
        title={`New token for ${agent.name}?`}
        message="The token it has now stops working at once: its connections stop until it uses the new one."
        confirmText="Make a new token"
        danger={false}
        busy={newToken.isPending}
        onCancel={() => setAsking(null)}
        onConfirm={() => {
          setAsking(null);
          newToken.mutateAsync({ id: agent.id, version: agent.version }).then(onToken, fail);
        }}
      />
      <ConfirmDialog
        open={asking === "delete"}
        title={`Delete ${agent.name}?`}
        message="Only an agent that did no work can be deleted. One that did cannot be: disable it, so the history keeps its name."
        busy={remove.isPending}
        onCancel={() => setAsking(null)}
        onConfirm={() => {
          setAsking(null);
          remove.mutateAsync(agent.id).then(() => toast(`Deleted ${agent.name}`), fail);
        }}
      />
    </li>
  );
}
