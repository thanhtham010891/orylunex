import { useEffect, useEffectEvent } from "react";
import { Link } from "react-router";
import { blockingError } from "../../shared/api/refresh";
import { visible } from "../../shared/lib/allShown";
import { QueryError } from "../../shared/ui/Feedback";
import { useDependencies } from "../dependencies";
import { isDone } from "../tasks";

/** The tasks that led to a milestone. `name`: of the milestone, among others. `onRead`: they are on screen. */
export function MilestoneTasks({ of, name, onRead }: { of: number; name?: string; onRead: () => void }) {
  const { data, error } = useDependencies(of);
  const isRead = !!data;
  const tell = useEffectEvent(onRead);
  useEffect(() => {
    if (isRead) tell();
  }, [isRead]);
  if (blockingError(error, data)) return <QueryError error={error} what="Its tasks" compact />;
  if (!data)
    return (
      <div role="status" className="my-4">
        <span className="sr-only">Loading its tasks</span>
        <div className="skeleton" />
      </div>
    );
  if (!data.blocked_by.length) return null;
  const label = name === undefined ? "Its tasks" : `Tasks of #${of} ${visible(name)}`;
  return (
    <>
      {name !== undefined && <p className="mt-4 -mb-2 text-[13px] font-medium break-words">{label}</p>}
      <ul aria-label={label} className="my-4 divide-y divide-line border-y border-line text-sm">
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
    </>
  );
}
