import type { ReactNode } from "react";
import { Link } from "react-router";
import type { NamedFile, ShownFiles, TextFiles } from "../../shared/lib/fileLinks";
import { Quoted } from "../../shared/ui/ActivityTimeline";
import { Icon } from "../../shared/ui/Icon";
import { useAttachmentBlob, useAttachments } from "./api";
import { fileHref, isImage } from "./format";
import type { Attachment } from "./types";
import { useSeen } from "./useSeen";
import { ACCEPT, useUploads } from "./useUploads";

/** An image in a text, small; its link until it is loaded, or when it cannot be. */
function Picture({ attachment, label }: { attachment: Attachment; label: ReactNode }) {
  const { ref, seen } = useSeen<HTMLAnchorElement>();
  const view = useAttachmentBlob(attachment, seen);
  return (
    <Link ref={ref} to={fileHref(attachment)} target="_blank" rel="noopener noreferrer">
      {view ? (
        <img
          src={view}
          alt={(typeof label === "string" && label) || attachment.filename}
          className="inline-block max-h-60 max-w-full rounded-md border border-line"
        />
      ) : (
        label || attachment.filename
      )}
    </Link>
  );
}

/** A file named in a text: a link to its page, or a picture. */
function FileInText({ file, label, picture }: { file: Attachment; label: ReactNode; picture: boolean }) {
  if (picture && isImage(file)) return <Picture attachment={file} label={label} />;
  return (
    <Link to={fileHref(file)} target="_blank" rel="noopener noreferrer" className="mention" title={file.filename}>
      <Icon name="paperclip" className="size-3 self-center text-muted" />
      <span>{label || file.filename}</span>
    </Link>
  );
}

const named = (a: Attachment): NamedFile => ({ id: a.id, name: a.filename, image: isImage(a) });

/** A file a text on a task names: one of that task only. One that was deleted keeps the name the text gave it, and
 * says so. */
function NamedInText({
  taskId,
  id,
  label,
  picture,
}: {
  taskId: number;
  id: number;
  label: ReactNode;
  picture: boolean;
}) {
  const { data } = useAttachments(taskId);
  const file = data?.find((a) => a.id === id);
  if (file) return <FileInText file={file} label={label} picture={picture} />;
  return (
    <span>
      {label}
      {data && <span className="text-muted"> (deleted file)</span>}
    </span>
  );
}

/** A file the history says was attached; its name only once it is deleted. The event and the file are written at the
 * same instant, which tells apart two files of one name. */
function AttachedFile({ taskId, name, at }: { taskId: number; name: string; at: string }) {
  const { data } = useAttachments(taskId);
  const file = data?.find((a) => a.filename === name && a.created_at === at);
  if (!file) return <Quoted>{name}</Quoted>;
  return (
    <Link
      to={fileHref(file)}
      target="_blank"
      rel="noopener noreferrer"
      className="font-medium text-primary hover:underline"
    >
      {name}
    </Link>
  );
}

/** How the files of a task are shown where a text or the history names them. The task's files are read once one is. */
export const filesOf = (taskId: number): ShownFiles => ({
  show: (id, label, picture) => <NamedInText taskId={taskId} id={id} label={label} picture={picture} />,
  attached: (name, at) => <AttachedFile taskId={taskId} name={name} at={at} />,
});

/** The files of a task, for the texts written on it. */
export function useTextFiles(taskId: number): TextFiles {
  const { data } = useAttachments(taskId);
  const { upload, uploading } = useUploads(taskId);
  return {
    ...filesOf(taskId),
    options: (data ?? []).map(named),
    add: async (files) => (await upload(files)).map(named),
    adding: uploading,
    accept: ACCEPT,
  };
}
