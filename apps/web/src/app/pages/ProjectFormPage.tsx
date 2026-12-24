import { useParams } from "react-router";
import { useIsAdmin } from "../../features/account";
import { ProjectActions, ProjectForm, useProject } from "../../features/projects";
import { ColorDot } from "../../features/tasks";
import { useDocumentTitle } from "../../shared/lib/useDocumentTitle";
import { blockingError } from "../../shared/api/refresh";
import { BackLink, PageHeader, QueryError, SkeletonList } from "../../shared/ui/Feedback";
import { StartOrbitButton } from "./StartOrbitButton";

export function NewProjectPage() {
  useDocumentTitle("New project");
  return (
    <>
      <BackLink to="/">Back</BackLink>
      <PageHeader title="New project" />
      <ProjectForm project={null} />
    </>
  );
}

/** The settings of a project: its name, code, color and statuses, starting and pausing its agents and, for an admin,
 * deleting it. */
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
      <ProjectActions
        key={`actions-${id}`}
        project={data}
        start={<StartOrbitButton project={id} />}
        canDelete={admin}
      />
    </>
  );
}
