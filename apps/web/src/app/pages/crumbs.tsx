import type { ProjectColor } from "../../features/projects";
import { ColorDot } from "../../features/tasks";
import type { Crumb } from "../../shared/ui/Feedback";

/** The way to a page of a project: its name, then the page. */
export const projectCrumbs = (
  { id, name, color }: { id: number; name: string; color: ProjectColor },
  page: string,
): Crumb[] => [
  {
    label: (
      <>
        <ColorDot color={color} className="size-2" />
        <span className="truncate">{name}</span>
      </>
    ),
    to: `/projects/${id}`,
  },
  { label: page },
];
