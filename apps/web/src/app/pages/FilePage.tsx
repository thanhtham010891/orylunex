import { useParams } from "react-router";
import { AttachmentView, useAttachments } from "../../features/attachments";
import { useTask } from "../../features/tasks";
import { blockingError } from "../../shared/api/refresh";
import { useDocumentTitle } from "../../shared/lib/useDocumentTitle";
import { NotFound, QueryError, SkeletonList } from "../../shared/ui/Feedback";

/** One file of a task, read in the browser. */
export function FilePage() {
  const params = useParams();
  const taskId = Number(params.taskId);
  const { data: task } = useTask(taskId);
  const { data: files, error } = useAttachments(taskId);
  const file = files?.find((a) => a.id === Number(params.fileId));
  useDocumentTitle(file?.filename ?? "File");

  if (blockingError(error, files)) return <QueryError error={error} what="Task" id={taskId} />;
  if (!files) return <SkeletonList count={3} />;
  if (!file) return <NotFound title="File not found" message="This file does not exist or was deleted." />;
  return (
    <AttachmentView
      attachment={file}
      crumbs={[
        { label: `#${taskId} ${task?.title ?? ""}`, to: `/tasks/${taskId}#attachments` },
        { label: "Attachments" },
      ]}
    />
  );
}
