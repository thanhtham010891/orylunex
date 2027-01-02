import { PanelHead } from "../../shared/ui/PanelHead";
import { useEffect, useRef } from "react";
import { Link, useLocation, useParams } from "react-router";
import { useIsAdmin } from "../../features/account";
import { ConfigurationForm, OrbitLog, OrbitNow, useOrbit, useOrbitConfiguration } from "../../features/orbit";
import { useProject } from "../../features/projects";
import { blockingError } from "../../shared/api/refresh";
import { useDocumentTitle } from "../../shared/lib/useDocumentTitle";
import { PageHeader, QueryError, SkeletonList } from "../../shared/ui/Feedback";
import { projectCrumbs } from "./crumbs";

/** A project's orbit: what its team does now, for everybody, and its configuration and its log, for admins. */
export function OrbitPage() {
  const id = Number(useParams().projectId);
  const admin = useIsAdmin();
  const project = useProject(id);
  const orbit = useOrbit(id, { watched: true });
  useDocumentTitle(project.data ? `Orbit · ${project.data.name}` : "Orbit");
  const log = useRef<HTMLElement>(null);
  const { hash, key } = useLocation();
  const there = !!orbit.data && !!project.data;
  useEffect(() => {
    if (there && hash === "#log") log.current?.scrollIntoView?.({ block: "start" });
  }, [there, hash, key]);
  const error = blockingError(project.error, project.data) ?? blockingError(orbit.error, orbit.data);
  if (error) return <QueryError error={error} what="Project" id={id} />;
  if (!project.data || !orbit.data) return <SkeletonList count={2} />;
  const configuring = admin && hash === "#configuration";
  return (
    <>
      <PageHeader
        title={configuring ? "Configuration of orbit" : "Orbit"}
        crumbs={
          configuring
            ? projectCrumbs(project.data, { label: "Orbit", to: "#" }, { label: "Configuration" })
            : projectCrumbs(project.data, { label: "Orbit" })
        }
        actions={
          admin && (
            <Link className="btn" to={configuring ? "#" : "#configuration"}>
              {configuring ? "Back to orbit" : "Configuration"}
            </Link>
          )
        }
      />
      {/* Both stay: what is written in one is there when somebody comes back from the other. */}
      <div key={`now ${id}`} hidden={configuring}>
        <OrbitNow project={id} orbit={orbit.data} admin={admin} />
      </div>
      {admin && !configuring && orbit.data.installed && (
        <section key={`log ${id}`} id="log" ref={log} aria-labelledby="log-heading" className="mt-8 scroll-mt-4">
          <OrbitLog project={id} on={orbit.data.doing !== "off"} />
        </section>
      )}
      {admin && (
        <section
          key={`configuration ${id}`}
          aria-labelledby="configuration"
          className="card overflow-clip"
          hidden={!configuring}
        >
          <PanelHead id="configuration" icon="settings" title="Configuration" />
          <Configuration id={id} />
        </section>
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
