import { Link } from "react-router";
import { blockingError } from "../../shared/api/refresh";
import { visible } from "../../shared/lib/allShown";
import { QueryError } from "../../shared/ui/Feedback";
import { useDependencies } from "../dependencies";
import { isDone } from "../tasks";

/** The tasks that led to a milestone; nothing until they are read. */
export function MilestoneTasks({ of }: { of: number }) {
  const { data, error } = useDependencies(of);
  if (blockingError(error, data)) return <QueryError error={error} what="Its tasks" compact />;
  if (!data?.blocked_by.length) return null;
  return (
    <ul aria-label="Its tasks" className="my-4 divide-y divide-line border-y border-line text-sm">
      {data.blocked_by.map((t) => (
        <li key={t.id} className="flex gap-2.5 py-1.5">
          <span aria-hidden className={isDone(t) ? "text-success" : "text-muted"}>
            {isDone(t) ? "✓" : "○"}
          </span>
          <Link to={`/tasks/${t.id}`} className="min-w-0 break-words hover:text-primary">
            {visible(t.title)}
            {!isDone(t) && <span className="text-muted"> (not done)</span>}
          </Link>
        </li>
      ))}
    </ul>
  );
}
