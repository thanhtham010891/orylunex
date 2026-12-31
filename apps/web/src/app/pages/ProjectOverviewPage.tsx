import { useEffect } from "react";
import { Link, useLocation, useNavigate, useParams } from "react-router";
import { useOrbit } from "../../features/orbit";
import { ProjectDescription, useProject } from "../../features/projects";
import { ReportsPanel } from "../../features/reports";
import { AddTaskButton, ColorDot, StatsPanel, useStats } from "../../features/tasks";
import { formatDateTime } from "../../shared/lib/format";
import { useDocumentTitle } from "../../shared/lib/useDocumentTitle";
import { blockingError } from "../../shared/api/refresh";
import { PageHeader, QueryError, SkeletonList } from "../../shared/ui/Feedback";

/** What a project is: how its tasks stand, its description, edited in place, and its reports. Its views and its
 * settings are under it in the sidebar. */
export function ProjectOverviewPage() {
  const id = Number(useParams().projectId);
  const project = useProject(id);
  const orbit = useOrbit(id, { watched: false });
  const { data: stats } = useStats(id);
  const { search } = useLocation();
  const navigate = useNavigate();
  useDocumentTitle(project.data?.name ?? "Project");
  const tasks = `/projects/${id}/tasks`;
  // This address was the project's list: a link kept from then, with its view or filters, goes on to that list.
  useEffect(() => {
    if (search) void navigate(tasks + search, { replace: true });
  }, [navigate, search, tasks]);
  if (search) return null;
  if (project.isLoading) return <SkeletonList />;
  if (blockingError(project.error, project.data) || !project.data)
    return <QueryError error={project.error} what="Project" id={id} />;
  const p = project.data;

  return (
    <>
      <PageHeader
        title={
          <span className="flex gap-2.5">
            <ColorDot color={p.color} className="mt-[0.45em] size-3 shrink-0" />
            <span className="min-w-0">{p.name}</span>
          </span>
        }
        actions={
          <>
            {orbit.data?.installed && (
              <Link to={`/projects/${id}/orbit`} className="btn">
                Orbit
              </Link>
            )}
            <AddTaskButton project={id} />
          </>
        }
      />
      {p.agents_paused_at !== null && (
        <p
          role="status"
          className="mb-4 rounded-lg border border-warning/30 bg-warning-soft px-4 py-2.5 text-[13px] text-warning"
        >
          Agents paused since {formatDateTime(p.agents_paused_at)}: they read this project but change nothing in it.
        </p>
      )}
      <StatsPanel stats={stats} overdueTo={`${tasks}?overdue=true`} />
      <div className="flex flex-col gap-4">
        {/* By project: an editor left open must not go on to the next project. */}
        <ProjectDescription key={id} project={p} />
        <ReportsPanel project={id} />
      </div>
    </>
  );
}
