import { useParams } from "react-router";
import { useIsAdmin } from "../../features/account";
import { ConfigurationForm, OrbitLog, OrbitNow, useOrbit, useOrbitConfiguration } from "../../features/orbit";
import { useProject } from "../../features/projects";
import { ColorDot } from "../../features/tasks";
import { blockingError } from "../../shared/api/refresh";
import { useDocumentTitle } from "../../shared/lib/useDocumentTitle";
import { PageHeader, QueryError, Section, SkeletonList } from "../../shared/ui/Feedback";
import { TabbedSection } from "../../shared/ui/TabbedSection";

/** A project's orbit: what its team does now, for everybody, and its configuration and its log, for admins. */
export function OrbitPage() {
  const id = Number(useParams().projectId);
  const admin = useIsAdmin();
  const project = useProject(id);
  const orbit = useOrbit(id, { watched: true });
  useDocumentTitle(project.data ? `Orbit · ${project.data.name}` : "Orbit");
  const error = blockingError(project.error, project.data) ?? blockingError(orbit.error, orbit.data);
  if (error) return <QueryError error={error} what="Project" id={id} />;
  if (!project.data || !orbit.data) return <SkeletonList count={2} />;
  const name = (
    <>
      <ColorDot color={project.data.color} className="size-2" />
      {project.data.name}
    </>
  );
  const now = (
    <Section id="orbit-now" icon="play" title="Now" bodyClassName="">
      <OrbitNow key={id} project={id} orbit={orbit.data} admin={admin} />
    </Section>
  );
  return (
    <>
      <PageHeader title="Orbit" crumbs={[{ label: name, to: `/projects/${id}` }, { label: "Orbit" }]} />
      {admin ? (
        <TabbedSection
          label="Orbit"
          tabs={[
            { id: "now", icon: "play", title: "Now", content: now },
            {
              id: "configuration",
              icon: "settings",
              title: "Configuration",
              content: <Configuration key={id} id={id} />,
            },
            {
              id: "log",
              icon: "list",
              title: "Log",
              content: <OrbitLog key={id} project={id} on={orbit.data.doing !== "off"} />,
            },
          ]}
        />
      ) : (
        now
      )}
    </>
  );
}

function Configuration({ id }: { id: number }) {
  const { data, error } = useOrbitConfiguration(id);
  if (blockingError(error, data)) return <QueryError error={error} what="Configuration" id={id} />;
  if (!data) return <SkeletonList count={2} />;
  return <ConfigurationForm configuration={data} />;
}
