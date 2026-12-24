import { Link, useLocation } from "react-router";
import { Icon } from "../../shared/ui/Icon";
import { useStats } from "./api";

/** How many tasks of a scope are late, beside a list's views: it opens them in the view shown, without the other
 * filters. Nothing when none is late. */
export function OverdueLink({ project }: { project: number | "none" | undefined }) {
  const overdue = useStats(project).data?.overdue;
  const view = new URLSearchParams(useLocation().search).get("view");
  if (!overdue) return null;
  return (
    <Link
      to={view ? `?view=${encodeURIComponent(view)}&overdue=true` : "?overdue=true"}
      replace
      title="Show the overdue tasks"
      className="flex shrink-0 items-center gap-1 text-[13px] font-medium text-danger hover:underline"
    >
      <Icon name="alert" className="size-3.5" />
      {overdue} overdue
    </Link>
  );
}
