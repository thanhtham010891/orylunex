import { useState } from "react";
import { Link } from "react-router";
import { useIsAdmin } from "../../features/account";
import { StartOrbitDialog } from "../../features/agents";
import { useOrbit } from "../../features/orbit";
import { useProjects } from "../../features/projects";
import { Icon } from "../../shared/ui/Icon";

/** For an admin, in a project's settings: the way to its orbit, or the dialog that writes the orbit file of its agents
 * where orbit is only started in a terminal. */
export function StartOrbitButton({ project }: { project: number }) {
  const { data: projects = [] } = useProjects();
  const [open, setOpen] = useState(false);
  const orbit = useOrbit(project, { watched: false });
  if (!useIsAdmin()) return null;
  if (orbit.data?.installed)
    return (
      <Link to={`/projects/${project}/orbit`} className="btn">
        Orbit
      </Link>
    );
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
