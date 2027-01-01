import { useParams } from "react-router";
import { useProjects } from "../../features/projects";
import { OneProposal, useProposal } from "../../features/proposals";
import { ColorDot } from "../../features/tasks";
import { blockingError } from "../../shared/api/refresh";
import { useDocumentTitle } from "../../shared/lib/useDocumentTitle";
import { PageHeader, QueryError, SkeletonList } from "../../shared/ui/Feedback";

/** One decision of a PM, where an agent's text names it: also once it was answered. */
export function ProposalPage() {
  const id = Number(useParams().proposalId);
  const { data: proposal, error } = useProposal(id, true, false);
  const { data: projects } = useProjects();
  useDocumentTitle(`Proposal ${id}`);
  if (blockingError(error, proposal)) return <QueryError error={error} what="Proposal" id={id} />;
  if (!proposal) return <SkeletonList count={1} />;
  const project = projects?.find((p) => p.id === proposal.project_id);
  const name = (
    <>
      {project && <ColorDot color={project.color} className="size-2" />}
      {project?.name ?? `Project #${proposal.project_id}`}
    </>
  );
  return (
    <>
      <PageHeader
        title={`Proposal ${id}`}
        crumbs={[{ label: name, to: `/projects/${proposal.project_id}` }, { label: `Proposal ${id}` }]}
      />
      <OneProposal key={id} proposal={proposal} of={project} />
    </>
  );
}
