import { LIMITS } from "../../shared/api/limits";
import { Section } from "../../shared/ui/Feedback";
import { Icon } from "../../shared/ui/Icon";
import { InlineText } from "../../shared/ui/InlineText";
import { Markdown } from "../../shared/ui/Markdown";
import { TabbedSection } from "../../shared/ui/TabbedSection";
import { useInlineEdit } from "../../shared/ui/useInlineEdit";
import { useSetProjectDescription } from "./api";
import { ProjectActivity } from "./ProjectActivity";
import type { Project } from "./types";

/** A project's description and, in a tab beside it, who changed it, or paused the project's agents, and when. */
export function ProjectDescription({ project }: { project: Project }) {
  return (
    <TabbedSection
      label="Project details"
      tabs={[
        { id: "description", icon: "file", title: "Description", content: <Description project={project} /> },
        { id: "history", icon: "rotate", title: "History", content: <ProjectActivity projectId={project.id} /> },
      ]}
    />
  );
}

/** The description in markdown, edited in place. */
function Description({ project }: { project: Project }) {
  const { editing, open, close, button } = useInlineEdit();
  const save = useSetProjectDescription();
  return (
    <Section
      id="project-description"
      icon="file"
      title="Description"
      actions={
        !editing && (
          <button
            ref={button}
            type="button"
            className="btn btn-ghost btn-sm"
            aria-label="Edit description"
            onClick={open}
          >
            <Icon name="edit" className="size-3.5" />
            Edit
          </button>
        )
      }
    >
      {editing ? (
        <InlineText
          saved={project}
          what="project"
          name="Description"
          textOf={(saved) => saved.description}
          save={(version, description) => save.mutateAsync({ id: project.id, version, description })}
          saving={save.isPending}
          max={LIMITS.projectDescription}
          onClose={close}
        />
      ) : project.description.trim() ? (
        <Markdown text={project.description} />
      ) : (
        <button type="button" className="text-[13px] text-muted hover:text-primary" onClick={open}>
          No description. Add one…
        </button>
      )}
    </Section>
  );
}
