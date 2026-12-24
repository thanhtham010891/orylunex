import type { DragEvent } from "react";
import { useParams, useSearchParams } from "react-router";
import { useTextFiles } from "../../features/attachments";
import { TaskForm, type TaskType, useTask } from "../../features/tasks";
import { useDocumentTitle } from "../../shared/lib/useDocumentTitle";
import { blockingError } from "../../shared/api/refresh";
import { QueryError, SkeletonList } from "../../shared/ui/Feedback";

export function NewTaskPage() {
  const [params] = useSearchParams();
  const preset = Number(params.get("project"));
  const type: TaskType = params.get("type") === "milestone" ? "milestone" : "normal";
  useDocumentTitle(type === "milestone" ? "New milestone" : "New task");
  return (
    <TaskForm
      key={type}
      task={null}
      presetType={type}
      presetProject={Number.isInteger(preset) && preset > 0 ? preset : null}
    />
  );
}

/** By task: an upload of one never goes on to the next. */
export function EditTaskPage() {
  const id = Number(useParams().taskId);
  return <EditTask key={id} id={id} />;
}

/** A file dropped beside the box that takes it is ignored, rather than opened by the browser in place of the form. */
function ignoreFiles(event: DragEvent) {
  if (event.defaultPrevented || !event.dataTransfer.types.includes("Files")) return;
  event.preventDefault();
  event.dataTransfer.dropEffect = "none";
}

function EditTask({ id }: { id: number }) {
  const { data, isLoading, error } = useTask(id);
  const files = useTextFiles(id);
  useDocumentTitle(data ? `Edit: ${data.title}` : "Edit task");
  if (isLoading) return <SkeletonList count={2} />;
  if (blockingError(error, data) || !data) return <QueryError error={error} what="Task" id={id} />;
  return (
    <div onDragOver={ignoreFiles} onDrop={ignoreFiles}>
      <TaskForm task={data} presetProject={null} presetType={data.type} files={files} />
    </div>
  );
}
