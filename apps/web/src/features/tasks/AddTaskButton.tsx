import { Link } from "react-router";
import { type ProjectScope, scoped } from "../../shared/lib/projectParam";
import { Icon } from "../../shared/ui/Icon";
import { MENU_ITEM, MoreMenu } from "../../shared/ui/MoreMenu";

/** The form of a new task of a type, in `project` (none: in Home). */
export const newTaskHref = (project?: ProjectScope, type?: "milestone") => {
  const query = new URLSearchParams();
  if (type) query.set("type", type);
  if (project && project !== "none") query.set("project", String(project));
  const search = query.toString();
  return search ? `/tasks/new?${search}` : "/tasks/new";
};

/**
 * A page's Add task, the key n follows; its ▾ adds a milestone or a schedule in the same project (none: in Home)
 * instead. Put it last among a page's actions, or before the ⋯ only: its menu opens leftwards.
 */
export function AddTaskButton({ project }: { project?: number }) {
  return (
    <div className="flex">
      <Link to={newTaskHref(project)} className="btn btn-primary rounded-r-none" aria-keyshortcuts="n">
        <Icon name="plus" className="size-4" />
        Add task
      </Link>
      <MoreMenu
        label="Add something else"
        triggerClassName="btn btn-primary btn-icon w-7 rounded-l-none border-l border-l-on-fill/25"
        trigger={<Icon name="chevronRight" className="size-3.5 rotate-90" />}
      >
        <Link to={newTaskHref(project, "milestone")} className={`${MENU_ITEM} text-fg`}>
          <Icon name="diamond" className="size-4 text-primary" />
          Milestone
        </Link>
        <Link to={scoped("/schedules/new", project ?? "none")} className={`${MENU_ITEM} text-fg`}>
          <Icon name="repeat" className="size-4 text-primary" />
          Schedule
        </Link>
      </MoreMenu>
    </div>
  );
}
