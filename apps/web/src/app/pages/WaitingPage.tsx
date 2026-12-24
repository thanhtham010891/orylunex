import { WaitingQuestions } from "../../features/questions";
import { PageHeader } from "../../shared/ui/Feedback";
import { useScope } from "./scope";

export function WaitingPage() {
  const { project, crumbs } = useScope("Waiting for you");
  return (
    <>
      <PageHeader
        title="Waiting for you"
        crumbs={crumbs}
        subtitle="Questions the agents asked about their tasks, the oldest first. They wait for everyone, until one of you answers; the answer goes to the task's activity."
      />
      <WaitingQuestions key={project} project={project} />
    </>
  );
}
