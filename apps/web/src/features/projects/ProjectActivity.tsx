import { ActivityTimeline, type DescribedEvent } from "../../shared/ui/ActivityTimeline";
import { Section } from "../../shared/ui/Section";
import { type Restore, WhatChanged } from "../../shared/ui/OldText";
import { useProjectHistory } from "./api";
import { OldDescription } from "./OldDescription";
import type { Project, ProjectEvent } from "./types";

function describe(event: ProjectEvent, project: Project, restore: Restore): DescribedEvent {
  switch (event.type) {
    case "brief_changed": {
      const { from, to } = event.changes.description;
      const did = from === 0 ? "Wrote" : to === 0 ? "Removed" : "Changed";
      const agreed = event.changes.agreed_by ? `, agreed to by ${event.changes.agreed_by.name}` : "";
      const more = event.text_kept ? (
        <WhatChanged>
          <OldDescription project={project} event={event.id} restore={restore} />
        </WhatChanged>
      ) : (
        from > 0 && <p className="mt-0.5 text-xs text-muted">The text before was not kept</p>
      );
      return { icon: "edit", lines: [`${did} the description${agreed}`], more };
    }
    case "agents_paused":
      return { icon: "pause", lines: ["Paused the agents"] };
    case "agents_resumed":
      return { icon: "play", lines: ["Let the agents work again"] };
    case "orbit_configured":
      return { icon: "settings", lines: ["Changed the configuration of orbit"] };
    case "orbit_started":
      return { icon: "play", lines: ["Started orbit"] };
    case "orbit_stopped":
      return { icon: "pause", lines: [event.changes.reason ? "Orbit stopped by itself" : "Stopped orbit"] };
    case "orbit_force_stopped":
      return { icon: "pause", lines: ["Stopped orbit by force"] };
  }
}

/** Who changed the project's description, which its agents read as the people's word, who paused them or let them
 * work again, and who changed how orbit runs them; newest first. Each change of the description opens the text it replaced, which `restore` puts back. */
export function ProjectActivity({ project, restore }: { project: Project; restore: Restore }) {
  const history = useProjectHistory(project.id);
  return (
    <Section
      id="project-history"
      icon="rotate"
      title="History"
      count={history.total || undefined}
      bodyClassName="px-4 py-4"
    >
      <ActivityTimeline
        history={history}
        describe={(event) => describe(event, project, restore)}
        empty="No changes yet."
      />
    </Section>
  );
}
