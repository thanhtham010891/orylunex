import { Link } from "react-router";
import { blockingError } from "../../shared/api/refresh";
import { formatDateTime } from "../../shared/lib/format";
import { QueryError } from "../../shared/ui/Feedback";
import { useStuckTasks } from "./api";

/** On Waiting for you: the tasks the agents are stuck on (in one project), each a link to where a comment frees it.
 * Nothing while there is none. */
export function StuckTasks({ project }: { project?: number | "none" }) {
  const { data, error } = useStuckTasks(project);
  if (blockingError(error, data)) return <QueryError error={error} what="Stuck tasks" />;
  if (!data?.length) return null;
  return (
    <ol className="grid gap-3" aria-label="Stuck tasks">
      {data.map(({ task, actor, reason, since }) => (
        <li key={task.id} className="card min-w-0 px-4 py-3.5">
          <p className="break-words text-xs text-muted">
            <Link to={`/tasks/${task.id}#comments`} className="font-medium text-fg-2 hover:text-primary">
              #{task.id} {task.title}
            </Link>
            {" · "}
            <span className="font-semibold text-warning">{actor.name} is stuck</span>, {formatDateTime(since)}
          </p>
          <p className="mt-2 text-[13px]">
            {reason ??
              "The agents cannot go on with it. Write a comment on the task, or change it, and they try again."}
          </p>
        </li>
      ))}
    </ol>
  );
}
