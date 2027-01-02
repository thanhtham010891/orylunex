import { useParams } from "react-router";
import { useProjects } from "../../features/projects";
import { OneProposal, useProposal } from "../../features/proposals";
import { blockingError } from "../../shared/api/refresh";
import { useDocumentTitle } from "../../shared/lib/useDocumentTitle";
import { PageHeader, QueryError, SkeletonList } from "../../shared/ui/Feedback";
import { projectCrumbs } from "./crumbs";

/** One decision of a PM, where an agent's text names it: also once it was answered. */
export function ProposalPage() {
  const id = Number(useParams().proposalId);
  const { data: proposal, error } = useProposal(id, true, false);
  const { data: projects } = useProjects();
  useDocumentTitle(`Proposal ${id}`);
  if (blockingError(error, proposal)) return <QueryError error={error} what="Proposal" id={id} />;
  if (!proposal) return <SkeletonList count={1} />;
  const project = projects?.find((p) => p.id === proposal.project_id);
  const { project_id } = proposal;
  const title = `Proposal ${id}`;
  return (
    <>
      <PageHeader
        title={title}
        crumbs={
          project
            ? projectCrumbs(project, { label: title })
            : [{ label: `Project #${project_id}`, to: `/projects/${project_id}` }, { label: title }]
        }
      />
      <OneProposal key={id} proposal={proposal} of={project} />
    </>
  );
}
