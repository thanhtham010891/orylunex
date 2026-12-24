import { useState } from "react";
import { versionConflict } from "../../shared/api/http";
import { fetchStatusUsage, useSetProjectStatuses } from "./api";
import { StatusListEditor } from "./StatusListEditor";
import type { Project } from "./types";

/**
 * The project's statuses, grouped by category: rename, recolor, reorder inside a
 * category, add, delete (never the last of a category). Saving replaces the whole list; tasks of a deleted status
 * move to the first status left in its category, after a confirmation that says how many.
 */
export function StatusEditor({ project, onChanged }: { project: Project; onChanged?: (changed: boolean) => void }) {
  const save = useSetProjectStatuses();
  /** Bumped by a conflict, to start again with the latest list once it is loaded. */
  const [conflicts, setConflicts] = useState(0);
  // As wide as the project's form above it: the page's width.
  return (
    <StatusListEditor
      key={conflicts}
      statuses={project.statuses}
      intro="Name the steps of this project. Each status belongs to a category, which decides how tasks in it behave."
      usage={() => fetchStatusUsage(project.id)}
      onChanged={onChanged}
      busy={save.isPending}
      save={async (statuses) => {
        try {
          return (await save.mutateAsync({ id: project.id, version: project.version, statuses })).statuses;
        } catch (err) {
          if (versionConflict(err)) setConflicts((n) => n + 1);
          throw err;
        }
      }}
    />
  );
}
