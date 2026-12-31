import { useParams } from "react-router";
import { ConfigurationForm, useOrbitConfiguration } from "../../features/orbit";
import { useProject } from "../../features/projects";
import { ColorDot } from "../../features/tasks";
import { blockingError } from "../../shared/api/refresh";
import { useDocumentTitle } from "../../shared/lib/useDocumentTitle";
import { PageHeader, QueryError, SkeletonList } from "../../shared/ui/Feedback";
import { AdminOnly } from "../AdminOnly";

/** The configuration of a project's orbit, for admins. No link leads here before orbit can be started on the web. */
export function OrbitConfigurationPage() {
  return (
    <AdminOnly>
      <Configuration />
    </AdminOnly>
  );
}

function Configuration() {
  const id = Number(useParams().projectId);
  const project = useProject(id);
  const configuration = useOrbitConfiguration(id);
  useDocumentTitle(project.data ? `Orbit · ${project.data.name}` : "Orbit");
  const error = blockingError(project.error, project.data) ?? blockingError(configuration.error, configuration.data);
  if (error) return <QueryError error={error} what="Project" id={id} />;
  if (!project.data || !configuration.data) return <SkeletonList count={2} />;
  const name = (
    <>
      <ColorDot color={project.data.color} className="size-2" />
      {project.data.name}
    </>
  );
  return (
    <>
      <PageHeader title="Orbit" crumbs={[{ label: name, to: `/projects/${id}` }, { label: "Orbit" }]} />
      <ConfigurationForm key={id} configuration={configuration.data} />
    </>
  );
}
