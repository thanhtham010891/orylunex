import { useRef, useState, type DragEvent } from "react";
import { Link } from "react-router";
import { LIMITS } from "../../shared/api/limits";
import { formatBytes } from "../../shared/lib/format";
import { ConfirmDialog } from "../../shared/ui/ConfirmDialog";
import { Section } from "../../shared/ui/Section";
import { Icon } from "../../shared/ui/Icon";
import { useActionToast } from "../../shared/ui/Toast";
import { downloadAttachment, useAttachmentBlob, useAttachmentMutations, useAttachments, useFileLimits } from "./api";
import { describeFile, fileHref, isImage, isShown } from "./format";
import type { Attachment } from "./types";
import { useSeen } from "./useSeen";
import { ACCEPT, useUploads } from "./useUploads";

function AttachmentRow({ attachment, onDelete }: { attachment: Attachment; onDelete: () => void }) {
  const { ref, seen } = useSeen<HTMLLIElement>();
  // Only images are read here; any other file is read on its page, or when it is downloaded.
  const view = useAttachmentBlob(attachment, seen && isImage(attachment));
  const { fail } = useActionToast();
  const download = () => void downloadAttachment(attachment).catch(fail);
  const name = "block max-w-full truncate text-left text-[13px] font-medium hover:text-primary";
  return (
    <li
      ref={ref}
      data-attachment-id={attachment.id}
      className="group flex items-center gap-3 rounded-lg px-2 py-1.5 hover:bg-surface-2"
    >
      <div className="grid size-10 shrink-0 place-items-center overflow-hidden rounded-md border border-line bg-surface-2 text-muted">
        {view ? <img src={view} alt="" className="size-full object-cover" /> : <Icon name="file" className="size-5" />}
      </div>
      <div className="min-w-0 flex-1">
        {isShown(attachment) ? (
          <Link to={fileHref(attachment)} target="_blank" rel="noopener noreferrer" className={name}>
            {attachment.filename}
          </Link>
        ) : (
          <button type="button" className={`cursor-pointer ${name}`} onClick={download}>
            {attachment.filename}
          </button>
        )}
        <p className="text-xs text-muted">{describeFile(attachment)}</p>
      </div>
      <div className="flex shrink-0 gap-0.5 opacity-0 transition-opacity group-focus-within:opacity-100 group-hover:opacity-100 max-md:opacity-100">
        <button
          type="button"
          className="btn btn-ghost btn-icon size-7"
          aria-label={`Download "${attachment.filename}"`}
          title="Download"
          onClick={download}
        >
          <Icon name="download" className="size-4" />
        </button>
        <button
          type="button"
          className="btn btn-quiet-danger btn-icon size-7"
          aria-label={`Delete attachment "${attachment.filename}"`}
          title="Delete"
          onClick={onDelete}
        >
          <Icon name="trash" className="size-4" />
        </button>
      </div>
    </li>
  );
}

export function AttachmentPanel({ taskId }: { taskId: number }) {
  const { data: attachments = [], isLoading } = useAttachments(taskId);
  const { data: limits } = useFileLimits();
  const m = useAttachmentMutations(taskId);
  const { toast, fail } = useActionToast();
  const input = useRef<HTMLInputElement>(null);
  const [dragging, setDragging] = useState(false);
  const { upload, uploading } = useUploads(taskId);
  const [pendingDelete, setPendingDelete] = useState<Attachment | null>(null);

  const full = attachments.length >= LIMITS.attachmentsPerTask;

  function onDrop(event: DragEvent) {
    event.preventDefault();
    setDragging(false);
    void upload([...event.dataTransfer.files]);
  }

  return (
    <Section
      id="attachments-heading"
      icon="paperclip"
      title="Attachments"
      count={attachments.length || undefined}
      actions={
        <button
          type="button"
          className="btn btn-ghost btn-sm"
          disabled={full || !!uploading}
          onClick={() => input.current?.click()}
        >
          <Icon name="upload" className="size-3.5" />
          Upload
        </button>
      }
    >
      <input
        ref={input}
        type="file"
        multiple
        accept={ACCEPT}
        className="sr-only"
        aria-label="Choose files to attach"
        tabIndex={-1}
        onChange={(e) => {
          void upload([...(e.target.files ?? [])]);
          e.target.value = "";
        }}
      />

      {isLoading ? (
        <div className="skeleton h-14" />
      ) : (
        <>
          {attachments.length > 0 && (
            <ul aria-label="Attachments" className="-mx-2 mb-3 flex flex-col">
              {attachments.map((a) => (
                <AttachmentRow key={a.id} attachment={a} onDelete={() => setPendingDelete(a)} />
              ))}
            </ul>
          )}

          {!full && (
            <div
              data-testid="dropzone"
              onDragOver={(e) => {
                e.preventDefault();
                setDragging(true);
              }}
              onDragLeave={() => setDragging(false)}
              onDrop={onDrop}
              className={`flex flex-col items-center justify-center gap-1 rounded-lg border border-dashed px-4 py-5 text-center transition-colors ${
                dragging ? "border-primary bg-primary-soft" : "border-line-strong"
              }`}
            >
              {uploading ? (
                <p className="text-[13px] text-fg-2" role="status">
                  Uploading “{uploading}”…
                </p>
              ) : (
                <>
                  <Icon name="upload" className="size-5 text-muted" />
                  <p className="text-[13px] text-fg-2">
                    Drop files here or{" "}
                    <button
                      type="button"
                      className="cursor-pointer font-medium text-primary hover:underline"
                      onClick={() => input.current?.click()}
                    >
                      browse
                    </button>
                  </p>
                  <p className="hint">
                    Images, PDF, text, Markdown, CSV or JSON{limits && ` up to ${formatBytes(limits.file)}`} · MP3, M4A,
                    WAV, Ogg or WebM audio{limits && ` up to ${formatBytes(limits.audio)}`}
                  </p>
                </>
              )}
            </div>
          )}
          {full && <p className="hint">Limit of {LIMITS.attachmentsPerTask} attachments reached.</p>}
        </>
      )}

      <ConfirmDialog
        open={pendingDelete !== null}
        title="Delete attachment?"
        message={`"${pendingDelete?.filename ?? ""}" will be permanently deleted.`}
        busy={m.remove.isPending}
        onCancel={() => setPendingDelete(null)}
        onConfirm={() => {
          const target = pendingDelete;
          setPendingDelete(null);
          if (!target) return;
          m.remove.mutate(target.id, {
            onSuccess: () => toast(`Deleted "${target.filename}"`),
            onError: fail,
          });
        }}
      />
    </Section>
  );
}
