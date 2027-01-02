import type { ProjectColor } from "../../features/projects";
import { ProjectName } from "../../features/tasks";
import type { Crumb } from "../../shared/ui/Feedback";

/** The way to a page of a project: its name, then what leads to the page, and the page. */
export const projectCrumbs = (
  project: { id: number; name: string; color: ProjectColor },
  ...pages: Crumb[]
): Crumb[] => [
  {
    label: <ProjectName project={project} />,
    to: `/projects/${project.id}`,
  },
  ...pages,
];
