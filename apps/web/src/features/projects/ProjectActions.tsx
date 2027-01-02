import { PanelHead } from "../../shared/ui/PanelHead";
import { type ReactNode, useState } from "react";
import { formatDateTime } from "../../shared/lib/format";
import { Icon } from "../../shared/ui/Icon";
import { useActionToast } from "../../shared/ui/Toast";
import { useSetAgentsPaused } from "./api";
import { DeleteProjectDialog } from "./DeleteProjectDialog";
import type { Project } from "./types";

const ROW = "flex flex-wrap items-center justify-between gap-x-6 gap-y-3 px-4 py-5";

/** What a project's settings do at once, with nothing to save: pausing its agents, and deleting it.
 * `canDelete`: whether to offer the delete. `leaves`: what a delete leaves behind, said before it. */
export function ProjectActions({
  project,
  canDelete,
  leaves,
}: {
  project: Project;
  canDelete: boolean;
  leaves?: ReactNode;
}) {
  const [confirmDelete, setConfirmDelete] = useState(false);
  const setPaused = useSetAgentsPaused();
  const { run } = useActionToast();
  const { id, version } = project;
  const paused = project.agents_paused_at !== null;
  return (
    <>
      <section aria-labelledby="project-agents" className="card mt-6">
        <PanelHead id="project-agents" icon="pause" title="Agents" />
        <div className={ROW}>
          <div className="min-w-0 flex-1 basis-60">
            <p className="text-[13px] text-fg-2">
              {paused
                ? `Paused since ${formatDateTime(project.agents_paused_at)}: they read this project but change nothing in it.`
                : "They read and change this project. Paused, they only read it."}
            </p>
          </div>
          <button
            type="button"
            className="btn"
            // Not `disabled`, which would drop the focus.
            aria-disabled={setPaused.isPending}
            onClick={() => {
              if (setPaused.isPending) return;
              void run(
                () => setPaused.mutateAsync({ id, version, paused: !paused }),
                paused ? "Agents resumed" : "Agents paused",
              );
            }}
          >
            <Icon name={paused ? "play" : "pause"} className="size-4" />
            {paused ? "Resume agents" : "Pause agents"}
          </button>
        </div>
      </section>
      {canDelete && (
        <section aria-labelledby="project-delete" className="card mt-6">
          <PanelHead id="project-delete" icon="trash" title="Delete this project" />
          <div className={ROW}>
            <div className="min-w-0 flex-1 basis-60">
              <p className="text-[13px] text-fg-2">Its tasks and schedules move to the trash.</p>
            </div>
            <button type="button" className="btn btn-ghost-danger max-sm:-ml-3" onClick={() => setConfirmDelete(true)}>
              <Icon name="trash" className="size-4" />
              Delete
            </button>
          </div>
        </section>
      )}
      <DeleteProjectDialog project={project} open={confirmDelete} onClose={() => setConfirmDelete(false)}>
        {confirmDelete && leaves}
      </DeleteProjectDialog>
    </>
  );
}
