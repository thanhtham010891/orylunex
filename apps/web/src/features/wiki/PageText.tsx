import { useEffect, useRef } from "react";
import { LIMITS } from "../../shared/api/limits";
import type { TextFiles } from "../../shared/lib/fileLinks";
import { Icon } from "../../shared/ui/Icon";
import { InlineText } from "../../shared/ui/InlineText";
import { Markdown } from "../../shared/ui/Markdown";
import { Section } from "../../shared/ui/Section";
import { useSectionTab } from "../../shared/ui/sectionTab";
import { useActionToast } from "../../shared/ui/Toast";
import type { useInlineEdit } from "../../shared/ui/useInlineEdit";
import { toggleTaskAt, useMentionOptions, useMentionsOf } from "../tasks";
import { useEditPage } from "./api";
import type { WikiPage } from "./types";

/** The text of a page, shown whole, edited in place; a box in it is ticked with a click. `draft`: an old text to start
 * the editor with. `files`: those of the page, which the text can name. */
export function PageText({
  page,
  files,
  edit: { editing, open, close, button },
  draft,
}: {
  page: WikiPage;
  files?: TextFiles;
  edit: ReturnType<typeof useInlineEdit>;
  draft?: string;
}) {
  const save = useEditPage(page.id);
  const { fail } = useActionToast();
  const mention = useMentionsOf(page.id);
  const mentions = useMentionOptions(page.project_id);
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

  const toggle = (offset: number, checked: boolean) => {
    const text = toggleTaskAt(page.text, offset, checked);
    if (text !== null) save.mutate({ version: page.version, text }, { onError: fail });
  };
  return (
    <Section
      id="page-text"
      icon="file"
      title="Text"
      actions={
        !editing && (
          <button ref={button} type="button" className="btn btn-ghost btn-sm" aria-label="Edit text" onClick={open}>
            <Icon name="edit" className="size-3.5" />
            Edit
          </button>
        )
      }
    >
      {editing ? (
        <div ref={editor}>
          <InlineText
            saved={page}
            what="page"
            name="Text"
            textOf={(saved) => saved.text}
            save={(version, text) => save.mutateAsync({ version, text })}
            saving={save.isPending}
            max={LIMITS.description}
            draft={draft}
            note={
              draft === undefined
                ? undefined
                : "This is the old text. Save it to put it back, or cancel to keep the current one."
            }
            mentions={mentions}
            files={files}
            onClose={close}
          />
        </div>
      ) : page.text ? (
        <Markdown text={page.text} onToggle={toggle} busy={save.isPending} mention={mention} file={files?.show} />
      ) : (
        <button type="button" className="text-[13px] text-muted hover:text-primary" onClick={open}>
          No text. Add one…
        </button>
      )}
    </Section>
  );
}
