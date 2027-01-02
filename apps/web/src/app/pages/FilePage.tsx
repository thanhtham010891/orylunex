import { useState } from "react";
import { useParams } from "react-router";
import { AttachmentView, isAudio, useAttachments } from "../../features/attachments";
import { useProjects } from "../../features/projects";
import { SpeechToText } from "../../features/speech";
import { useTask } from "../../features/tasks";
import { blockingError } from "../../shared/api/refresh";
import { useDocumentTitle } from "../../shared/lib/useDocumentTitle";
import { NotFound, QueryError, SkeletonList } from "../../shared/ui/Feedback";

/** One file of a task, read in the browser. */
export function FilePage() {
  const params = useParams();
  const taskId = Number(params.taskId);
  const { data: task } = useTask(taskId);
  const { data: projects } = useProjects();
  const { data: files, error } = useAttachments(taskId);
  const found = files?.find((a) => a.id === Number(params.fileId));
  const [last, setLast] = useState(found);
  if (found && found !== last) setLast(found);
  // A recording stays when somebody deletes it meanwhile: its text may not be saved yet.
  const file = found ?? (last && last.id === Number(params.fileId) && isAudio(last) ? last : undefined);
  useDocumentTitle(file?.filename ?? "File");

  if (blockingError(error, files)) return <QueryError error={error} what="Task" id={taskId} />;
  if (!files) return <SkeletonList count={3} />;
  if (!file) return <NotFound title="File not found" message="This file does not exist or was deleted." />;
  const project = projects?.find(({ id }) => id === task?.project_id);
  return (
    <>
      <AttachmentView
        attachment={file}
        crumbs={[
          { label: `#${taskId} ${task?.title ?? ""}`, to: `/tasks/${taskId}#attachments` },
          { label: "Attachments" },
        ]}
      />
      {isAudio(file) && (
        <SpeechToText key={file.id} recording={file} names={`${project?.name ?? ""}\n${task?.title ?? ""}`} />
      )}
    </>
  );
}
