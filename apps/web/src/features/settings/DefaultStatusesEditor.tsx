import { useState } from "react";
import { versionConflict } from "../../shared/api/http";
import { type ProjectStatusInput, StatusListEditor } from "../projects";
import { useSetDefaultStatuses } from "./api";
import type { OrgSettings } from "./types";

/**
 * The statuses of new projects, saved on their own with the settings' version. `onSaved` hands back the settings
 * after a save, and `onConflict` the latest ones after a conflict (the editor then starts again with their list).
 */
export function DefaultStatusesEditor({
  settings,
  onSaved,
  onConflict,
}: {
  settings: OrgSettings;
  onSaved: (latest: OrgSettings) => void;
  onConflict: (latest: OrgSettings) => void;
}) {
  const setDefaults = useSetDefaultStatuses();
  /** Bumped by a conflict, to remount the editor with the latest list. */
  const [conflicts, setConflicts] = useState(0);
  return (
    // Remounted after a conflict (with the latest list); a new saved list is followed while nothing is edited.
    <>
      <StatusListEditor
        key={conflicts}
        title="Statuses of new projects"
        intro="New projects start with these statuses; existing projects keep theirs. Each status belongs to a category, which decides how tasks in it behave."
        // The server keeps only project colors and the four categories, so the list fits the editor.
        statuses={settings.default_statuses as ProjectStatusInput[]}
        busy={setDefaults.isPending}
        save={async (statuses) => {
          try {
            const saved = await setDefaults.mutateAsync({ version: settings.version, statuses });
            onSaved(saved);
            // As above: the server keeps only project colors and the four categories.
            return saved.default_statuses as ProjectStatusInput[];
          } catch (err) {
            const latest = versionConflict<OrgSettings>(err);
            if (latest) {
              // The editor remounts with the latest list and shows the conflict in a toast.
              onConflict(latest);
              setConflicts((n) => n + 1);
            }
            throw err;
          }
        }}
      />
    </>
  );
}
