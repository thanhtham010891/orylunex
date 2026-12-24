import type { TextFiles } from "../../../shared/lib/fileLinks";
import { Collapsible } from "../../../shared/ui/Collapsible";
import { Section } from "../../../shared/ui/Feedback";
import { Icon } from "../../../shared/ui/Icon";
import { Markdown } from "../../../shared/ui/Markdown";
import { useActionToast } from "../../../shared/ui/Toast";
import { useInlineEdit } from "../../../shared/ui/useInlineEdit";
import { useEditTask, useTaskMentions } from "../api";
import { MentionChip } from "../mentions";
import { toggleTaskAt } from "./toggleTask";
import type { Task } from "../types";
import { InlineText } from "./InlineText";

/**
 * The description of a task, edited in place. Ticking a task-list item saves the description with that one box changed:
 * a small action (no toast when it works), refused with 409 when someone changed the task meanwhile. The boxes stay
 * off until the saved task is back, so a second tick is based on the new version. `files`: those of the task, which the
 * text can name and show.
 */
export function TaskDescription({ task, files }: { task: Task; files?: TextFiles }) {
  const { editing, open, close, button } = useInlineEdit();
  const edit = useEditTask();
  const { fail } = useActionToast();
  const mentioned = useTaskMentions(task.id).data?.mentions;
  const mention = (id: number) => <MentionChip id={id} task={mentioned?.find((t) => t.id === id)} />;
  const toggle = (offset: number, checked: boolean) => {
    const description = toggleTaskAt(task.description, offset, checked);
    if (description === null) return;
    edit.mutate({ id: task.id, version: task.version, data: { description } }, { onError: fail });
  };
  return (
    <Section
      id="desc-heading"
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
        <InlineText task={task} field="description" files={files} onClose={close} />
      ) : task.description ? (
        <Collapsible>
          <Markdown
            text={task.description}
            onToggle={toggle}
            busy={edit.isPending}
            mention={mention}
            file={files?.show}
          />
        </Collapsible>
      ) : (
        <button type="button" className="text-[13px] text-muted hover:text-primary" onClick={open}>
          No description. Add one…
        </button>
      )}
    </Section>
  );
}
