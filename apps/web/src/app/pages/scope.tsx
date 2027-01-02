import { useProjects } from "../../features/projects";
import { useDocumentTitle } from "../../shared/lib/useDocumentTitle";
import { useProjectParam } from "../../shared/lib/projectParam";
import { projectCrumbs } from "./crumbs";

/**
 * The scope of a view from the address (`?project=`): one project, or Home without it. The page's breadcrumbs lead to
 * the project's page (or Home), and its title names it.
 */
export function useScope(view: string) {
  const project = useProjectParam();
  const { data: projects = [] } = useProjects();
  const found = projects.find((p) => p.id === project);
  const name = project === "none" ? "Home" : (found?.name ?? `Project #${project}`);
  useDocumentTitle(`${view} · ${name}`);
  const crumbs = found
    ? projectCrumbs(found, view)
    : [{ label: name, to: project === "none" ? "/" : `/projects/${project}` }, { label: view }];
  return { project, crumbs };
}
