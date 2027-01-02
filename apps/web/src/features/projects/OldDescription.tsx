import { OldText, type Restore } from "../../shared/ui/OldText";
import { useOldDescription } from "./api";
import type { Project } from "./types";

interface Props {
  project: Project;
  /** The change of the description that replaced it. */
  event: number;
  restore: Restore;
}

/** What one change of the description replaced. */
export const OldDescription = ({ project, event, restore }: Props) => (
  <OldText
    query={useOldDescription(project.id, event)}
    current={project.description}
    name="description"
    restore={restore}
  />
);
