import { useState } from "react";
import { useParams } from "react-router";
import { AttachmentView, isAudio, useAttachments } from "../../features/attachments";
import { useProjects } from "../../features/projects";
import { SpeechToText } from "../../features/speech";
import { usePageNamed, useTask } from "../../features/tasks";
import { blockingError } from "../../shared/api/refresh";
import { wikiHref } from "../../shared/lib/wikiHref";
import { useDocumentTitle } from "../../shared/lib/useDocumentTitle";
import { NotFound, QueryError, SkeletonList } from "../../shared/ui/Feedback";
import { isPage } from "./ToPage";

/** One file of a task, or of a page of a wiki, read in the browser. */
export function FilePage() {
  const params = useParams();
  const taskId = Number(params.taskId);
  const { data: task, error: noTask } = useTask(taskId);
  const page = usePageNamed(isPage(noTask) ? taskId : null).data?.[0];
  const of = task ?? page;
  const href = page?.project_id ? wikiHref(page.project_id, page.id) : `/tasks/${taskId}`;
  const { data: projects } = useProjects();
  const { data: files, error } = useAttachments(taskId);
  const found = files?.find((a) => a.id === Number(params.fileId));
  const [last, setLast] = useState(found);
  if (found && found !== last) setLast(found);
  // A recording stays when somebody deletes it meanwhile: its text may not be saved yet.
  const file = found ?? (last && last.id === Number(params.fileId) && isAudio(last) ? last : undefined);
  useDocumentTitle(file?.filename ?? "File");

  if (blockingError(error, files)) return <QueryError error={error} what={page ? "Page" : "Task"} id={taskId} />;
  if (!files) return <SkeletonList count={3} />;
  if (!file) return <NotFound title="File not found" message="This file does not exist or was deleted." />;
  const project = projects?.find(({ id }) => id === of?.project_id);
  return (
    <>
      <AttachmentView
        attachment={file}
        crumbs={[{ label: `#${taskId} ${of?.title ?? ""}`, to: `${href}#attachments` }, { label: "Attachments" }]}
      />
      {isAudio(file) && (
        <SpeechToText key={file.id} recording={file} names={`${project?.name ?? ""}\n${of?.title ?? ""}`} />
      )}
    </>
  );
}
