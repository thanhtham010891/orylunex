import { Link } from "react-router";
import { MilestoneList, newTaskHref } from "../../features/tasks";
import { PageHeader } from "../../shared/ui/Feedback";
import { Icon } from "../../shared/ui/Icon";
import { useScope } from "./scope";

/** The milestones of a project or of Home: those ahead, the nearest first, then those reached. */
export function MilestonesPage() {
  const { project, crumbs } = useScope("Milestones");
  return (
    <>
      <PageHeader
        title="Milestones"
        crumbs={crumbs}
        actions={
          <Link to={newTaskHref(project, "milestone")} className="btn btn-primary" aria-keyshortcuts="n">
            <Icon name="plus" className="size-4" />
            New milestone
          </Link>
        }
      />
      <div className="grid gap-6">
        <MilestoneList project={project} />
        <MilestoneList project={project} reached />
      </div>
    </>
  );
}
