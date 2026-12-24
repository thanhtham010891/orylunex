import { scoped } from "../../shared/lib/projectParam";
import { Link } from "react-router";
import { describeRule, nextRunLabel, StateChip, useSchedules } from "../../features/schedules";
import { PriorityChip, ProjectChip } from "../../features/tasks";
import { blockingError } from "../../shared/api/refresh";
import { EmptyState, PageHeader, QueryError, SkeletonList } from "../../shared/ui/Feedback";
import { Icon } from "../../shared/ui/Icon";
import { useScope } from "./scope";

export function SchedulesPage() {
  const { project, crumbs } = useScope("Schedules");
  const { data, isLoading, error } = useSchedules({ project });
  const schedules = data ?? [];

  return (
    <>
      <PageHeader
        title="Schedules"
        crumbs={crumbs}
        subtitle="Work that comes back. A schedule creates its runs on a fixed schedule, or when the previous one is done."
        actions={
          <Link to={scoped("/schedules/new", project)} className="btn btn-primary">
            <Icon name="plus" className="size-4" />
            New schedule
          </Link>
        }
      />

      {isLoading ? (
        <SkeletonList />
      ) : blockingError(error, data) ? (
        <QueryError error={error} what="Schedules" />
      ) : schedules.length === 0 ? (
        <EmptyState
          icon="repeat"
          title="No schedules yet"
          message="Create a schedule for work that repeats, like a weekly report."
        />
      ) : (
        <ul aria-label="Schedules" className="card divide-y divide-line overflow-hidden">
          {schedules.map((s) => (
            <li
              key={s.id}
              data-id={s.id}
              className="relative flex flex-wrap items-center gap-3 px-4 py-3 hover:bg-surface-2/60"
            >
              <Icon name="repeat" className="size-4 text-primary" />
              <div className="min-w-0 flex-1">
                <Link
                  to={`/schedules/${s.id}`}
                  className="truncate text-sm font-medium after:absolute after:inset-0 hover:text-primary"
                >
                  {s.title}
                </Link>
                <p className="mt-0.5 truncate text-xs text-muted">{describeRule(s.rule)}</p>
              </div>
              <div className="flex shrink-0 flex-wrap items-center gap-1.5">
                {s.project && <ProjectChip project={s.project} />}
                {nextRunLabel(s) && (
                  <span className="chip" title={s.next_run_at ? "Next run" : "Due date of the open run"}>
                    <Icon name="calendar" className="size-3" />
                    {nextRunLabel(s)}
                  </span>
                )}
                {s.streak > 1 && (
                  <span className="chip text-success" title="Done runs in a row">
                    <Icon name="check" className="size-3" />
                    {s.streak} in a row
                  </span>
                )}
                <PriorityChip priority={s.priority} />
                <StateChip state={s.state} />
              </div>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
