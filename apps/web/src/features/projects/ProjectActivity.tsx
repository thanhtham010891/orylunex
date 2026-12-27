import { ActivityTimeline, type DescribedEvent } from "../../shared/ui/ActivityTimeline";
import { Section } from "../../shared/ui/Feedback";
import { useProjectHistory } from "./api";
import type { ProjectEvent } from "./types";

function describe(event: ProjectEvent): DescribedEvent {
  switch (event.type) {
    case "brief_changed": {
      const { from, to } = event.changes.description;
      const did = from === 0 ? "Wrote" : to === 0 ? "Removed" : "Changed";
      const agreed = event.changes.agreed_by ? `, agreed to by ${event.changes.agreed_by.name}` : "";
      return { icon: "edit", lines: [`${did} the description${agreed}`] };
    }
    case "agents_paused":
      return { icon: "pause", lines: ["Paused the agents"] };
    case "agents_resumed":
      return { icon: "play", lines: ["Let the agents work again"] };
  }
}

/** Who changed the project's description, which its agents read as the people's word, and who paused them or let them
 * work again; newest first. */
export function ProjectActivity({ projectId }: { projectId: number }) {
  const history = useProjectHistory(projectId);
  return (
    <Section
      id="project-history"
      icon="rotate"
      title="History"
      count={history.total || undefined}
      bodyClassName="px-4 py-4"
    >
      <ActivityTimeline history={history} describe={describe} empty="No changes yet." />
    </Section>
  );
}
