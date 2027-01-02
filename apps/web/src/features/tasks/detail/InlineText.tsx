import { LIMITS } from "../../../shared/api/limits";
import type { TextFiles } from "../../../shared/lib/fileLinks";
import { InlineText as InlineEditor } from "../../../shared/ui/InlineText";
import { useEditTask } from "../api";
import { useMentionOptions } from "../mentions";
import type { Task } from "../types";

/** Edits a task's title or description in place. `files`: those a description can name. */
export function InlineText({
  task,
  field,
  files,
  onClose,
}: {
  task: Task;
  field: "title" | "description";
  files?: TextFiles;
  onClose: () => void;
}) {
  const edit = useEditTask();
  const mentions = useMentionOptions(task.project_id);
  const title = field === "title";
  return (
    <InlineEditor
      saved={task}
      what="task"
      name={title ? "Title" : "Description"}
      textOf={(saved) => saved[field]}
      save={(version, text) => edit.mutateAsync({ id: task.id, version, data: { [field]: text } })}
      saving={edit.isPending}
      max={title ? LIMITS.title : LIMITS.description}
      line={title}
      mentions={mentions}
      files={files}
      onClose={onClose}
    />
  );
}
