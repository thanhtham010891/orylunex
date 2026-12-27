import { useState } from "react";
import { useIsAdmin } from "../../features/account";
import { StartOrbitDialog } from "../../features/agents";
import { useProjects } from "../../features/projects";
import { Icon } from "../../shared/ui/Icon";

/** For an admin, in a project's settings: the dialog that writes the orbit file of its agents. */
export function StartOrbitButton({ project }: { project: number }) {
  const { data: projects = [] } = useProjects();
  const [open, setOpen] = useState(false);
  if (!useIsAdmin()) return null;
  return (
    <>
      <button type="button" className="btn" onClick={() => setOpen(true)}>
        <Icon name="file" className="size-4" />
        Start orbit
      </button>
      <StartOrbitDialog
        open={open}
        onClose={() => setOpen(false)}
        projects={projects.map((x) => ({ id: x.id, name: x.name, code: x.code, description: x.description }))}
        project={project}
      />
    </>
  );
}
