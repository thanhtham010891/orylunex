import { useIsAdmin } from "../../features/account";
import { useOrbitQuestions, WaitingOrbitQuestions } from "../../features/orbit";
import { useProjects } from "../../features/projects";
import { useProposalsForPeople, WaitingProposals } from "../../features/proposals";
import { NotifyButton, WaitingQuestions } from "../../features/questions";
import { StuckTasks, useStuckTasks } from "../../features/sessions";
import { PageHeader } from "../../shared/ui/Feedback";
import { useScope } from "./scope";

export function WaitingPage() {
  const { project, crumbs } = useScope("Waiting for you");
  const { data: proposals } = useProposalsForPeople(project);
  const { data: stuck } = useStuckTasks(project);
  const admin = useIsAdmin();
  const { data: asked } = useOrbitQuestions(project, admin);
  const of = useProjects().data?.find((p) => p.id === project);
  return (
    <>
      <PageHeader
        title="Waiting for you"
        crumbs={crumbs}
        subtitle="What the agents propose or ask, and the tasks they are stuck on. Each waits for everyone, until one of you answers."
        actions={<NotifyButton />}
      />
      <div key={project} className="grid gap-3">
        <WaitingProposals project={project} of={of} />
        <WaitingOrbitQuestions project={project} admin={admin} />
        <StuckTasks project={project} />
        {/* Until the others are read, nothing says that none waits. */}
        <WaitingQuestions
          project={project}
          others={
            project !== "none" && (proposals?.length !== 0 || stuck?.length !== 0 || (admin && asked?.length !== 0))
          }
        />
      </div>
    </>
  );
}
