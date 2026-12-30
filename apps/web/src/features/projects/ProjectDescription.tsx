import { useEffect, useRef, useState } from "react";
import { useLocation, useNavigate } from "react-router";
import { LIMITS } from "../../shared/api/limits";
import { Section } from "../../shared/ui/Feedback";
import { Icon } from "../../shared/ui/Icon";
import { InlineText } from "../../shared/ui/InlineText";
import { Markdown } from "../../shared/ui/Markdown";
import { useSectionTab } from "../../shared/ui/sectionTab";
import { TabbedSection } from "../../shared/ui/TabbedSection";
import { useInlineEdit } from "../../shared/ui/useInlineEdit";
import { useSetProjectDescription } from "./api";
import { ProjectActivity } from "./ProjectActivity";
import { rulesByTag } from "./rulesByTag";
import type { Project } from "./types";

/** A project's description and, in a tab beside it, who changed it, or paused the project's agents, and when. An old
 * text is restored into the editor of the first tab, where the person reads it and saves it. */
export function ProjectDescription({ project }: { project: Project }) {
  const edit = useInlineEdit();
  const [draft, setDraft] = useState<string>();
  const location = useLocation();
  const navigate = useNavigate();

  function restore(text: string) {
    setDraft(text);
    edit.open();
    void navigate(
      { pathname: location.pathname, search: location.search, hash: "#description" },
      { replace: true, state: location.state as unknown },
    );
  }

  function close() {
    setDraft(undefined);
    edit.close();
  }

  const description = <Description project={project} edit={{ ...edit, close }} draft={draft} />;
  const activity = <ProjectActivity project={project} restore={edit.editing ? null : restore} />;
  return (
    <TabbedSection
      label="Project details"
      tabs={[
        { id: "description", icon: "file", title: "Description", content: description },
        { id: "history", icon: "rotate", title: "History", content: activity },
      ]}
    />
  );
}

/** The description in markdown, edited in place. `draft`: an old text to start the editor with. */
function Description({
  project,
  edit: { editing, open, close, button },
  draft,
}: {
  project: Project;
  edit: ReturnType<typeof useInlineEdit>;
  draft?: string;
}) {
  const save = useSetProjectDescription();
  // An old text opens the editor while the other tab is still shown: the focus follows once this one is, and only then.
  const active = useSectionTab()?.active;
  const editor = useRef<HTMLDivElement>(null);
  const focused = useRef(false);
  useEffect(() => {
    if (draft === undefined) focused.current = false;
    else if (active && !focused.current) {
      focused.current = true;
      editor.current?.querySelector("textarea")?.focus();
    }
  }, [active, draft]);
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
        <div ref={editor}>
          <InlineText
            saved={project}
            what="project"
            name="Description"
            textOf={(saved) => saved.description}
            save={(version, description) => save.mutateAsync({ id: project.id, version, description })}
            saving={save.isPending}
            max={LIMITS.projectDescription}
            draft={draft}
            note={
              draft === undefined
                ? undefined
                : "This is the old text. Save it to put it back, or cancel to keep the current one."
            }
            offer={{ label: "Add rules by tag", add: rulesByTag }}
            onClose={close}
          />
        </div>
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
