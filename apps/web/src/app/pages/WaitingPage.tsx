import { useProjects } from "../../features/projects";
import { useProposalsForPeople, WaitingProposals } from "../../features/proposals";
import { NotifyButton, WaitingQuestions } from "../../features/questions";
import { PageHeader } from "../../shared/ui/Feedback";
import { useScope } from "./scope";

export function WaitingPage() {
  const { project, crumbs } = useScope("Waiting for you");
  const { data: proposals } = useProposalsForPeople(project);
  const of = useProjects().data?.find((p) => p.id === project);
  return (
    <>
      <PageHeader
        title="Waiting for you"
        crumbs={crumbs}
        subtitle="What the agents propose or ask, the oldest first. Each waits for everyone, until one of you answers."
        actions={<NotifyButton />}
      />
      <div key={project} className="grid gap-3">
        <WaitingProposals project={project} of={of} />
        {/* Until the proposals are read, nothing says that none waits. */}
        <WaitingQuestions project={project} others={project !== "none" && proposals?.length !== 0} />
      </div>
    </>
  );
}
