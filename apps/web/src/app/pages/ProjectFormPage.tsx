import { Link, useParams } from "react-router";
import { useIsAdmin } from "../../features/account";
import { TeamSection } from "../../features/agents";
import { LeftBehind } from "../../features/orbit";
import { ProjectActions, ProjectForm, useProject } from "../../features/projects";
import { ProjectProposals } from "../../features/proposals";
import { ColorDot } from "../../features/tasks";
import { useDocumentTitle } from "../../shared/lib/useDocumentTitle";
import { blockingError } from "../../shared/api/refresh";
import { BackLink, PageHeader, QueryError, SkeletonList } from "../../shared/ui/Feedback";

export function NewProjectPage() {
  useDocumentTitle("New project");
  return (
    <>
      <PageHeader title="New project" back={<BackLink to="/">Back</BackLink>} />
      <ProjectForm project={null} />
    </>
  );
}

/** The settings of a project: its name, code, color and statuses, the team of its agents, pausing them and, for an
 * admin, deleting it. */
export function EditProjectPage() {
  const id = Number(useParams().projectId);
  const admin = useIsAdmin();
  const { data, isLoading, error } = useProject(id);
  useDocumentTitle(data ? `Settings · ${data.name}` : "Settings");
  if (isLoading) return <SkeletonList count={2} />;
  if (blockingError(error, data) || !data) return <QueryError error={error} what="Project" id={id} />;
  const project = (
    <>
      <ColorDot color={data.color} className="size-2" />
      {data.name}
    </>
  );
  return (
    <>
      <PageHeader title="Settings" crumbs={[{ label: project, to: `/projects/${id}` }, { label: "Settings" }]} />
      <ProjectForm key={id} project={data} />
      {/* By project: a dialog left open must not go on to the next one. */}
      <TeamSection
        key={`team-${id}`}
        project={data}
        admin={admin}
        start={
          admin && (
            <Link to={`/projects/${id}/orbit`} className="btn">
              Orbit
            </Link>
          )
        }
        proposals={<ProjectProposals project={id} of={data} />}
      />
      <ProjectActions key={`actions-${id}`} project={data} canDelete={admin} leaves={<LeftBehind project={id} />} />
    </>
  );
}
