import { PanelHead } from "../../shared/ui/PanelHead";
import { type ReactNode, useState } from "react";
import { useSearchParams } from "react-router";
import { blockingError } from "../../shared/api/refresh";
import { formatBytes } from "../../shared/lib/format";
import { ErrorBoundary } from "../../shared/ui/ErrorBoundary";
import { type Crumb, EmptyState, PageHeader, QueryError } from "../../shared/ui/Feedback";
import { Icon, type IconName } from "../../shared/ui/Icon";
import { Markdown } from "../../shared/ui/Markdown";
import { useActionToast } from "../../shared/ui/Toast";
import { downloadAttachment, useAttachmentBlob, useAttachmentContent, useAttachmentText } from "./api";
import { csvRows, indentJson, SHOWN_COLUMNS, SHOWN_MARKDOWN, SHOWN_ROWS, startOf } from "./fileText";
import { describeFile, isAudio, isImage, isShown } from "./format";
import type { Attachment } from "./types";

const Plain = ({ text }: { text: string }) => (
  <pre className="font-mono text-[13px] leading-relaxed [overflow-wrap:anywhere] whitespace-pre-wrap">{text}</pre>
);

const CutNote = ({ children }: { children: ReactNode }) => (
  <p className="mb-4 rounded-md border border-line bg-surface-2 px-3 py-2 text-[13px] text-fg-2" role="note">
    {children} Download the file to see all of it.
  </p>
);

function CsvTable({ text }: { text: string }) {
  // One more row than is shown says whether there are others.
  const rows = csvRows(text, SHOWN_ROWS + 1);
  const width = Math.max(0, ...rows.map((row) => row.length));
  const [head, ...body] = rows.slice(0, SHOWN_ROWS);
  const columns = Array.from({ length: Math.min(width, SHOWN_COLUMNS) }, (_, i) => i);
  if (!head) return <Plain text={text} />;
  return (
    <>
      {(rows.length > SHOWN_ROWS || width > SHOWN_COLUMNS) && (
        <CutNote>
          Only the first {SHOWN_ROWS} rows and {SHOWN_COLUMNS} columns are shown.
        </CutNote>
      )}
      <div className="md">
        <div className="md-table">
          <table>
            <thead>
              <tr>
                {columns.map((c) => (
                  <th key={c}>{head[c]}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {body.map((row, r) => (
                <tr key={r}>
                  {columns.map((c) => (
                    <td key={c}>{row[c]}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      </div>
    </>
  );
}

/** The types with a view of their own; the others, and these with `?view=source`, are shown as they were written. */
const FORMATTED: Record<string, (text: string) => ReactNode> = {
  "text/markdown": (text) => <Markdown text={text} />,
  "text/csv": (text) => <CsvTable text={text} />,
  "application/json": (text) => <Plain text={indentJson(text)} />,
};

function TextFile({ attachment, source }: { attachment: Attachment; source: boolean }) {
  const { data: text, error } = useAttachmentText(attachment);
  if (blockingError(error, text)) return <QueryError error={error} what="File" compact />;
  if (text === undefined) return <div className="skeleton h-40" />;
  const formatted = source ? undefined : FORMATTED[attachment.content_type];
  const markdown = formatted && attachment.content_type === "text/markdown";
  const shown = startOf(text, markdown ? SHOWN_MARKDOWN : undefined);
  const plain = <Plain text={shown} />;
  return (
    <>
      {shown.length < text.length && <CutNote>Only the start of this file is shown.</CutNote>}
      {/* A text that breaks its view (thousands of nested quotes) is shown as it was written. */}
      {formatted ? <ErrorBoundary fallback={plain}>{formatted(shown)}</ErrorBoundary> : plain}
    </>
  );
}

function ImageFile({ attachment }: { attachment: Attachment }) {
  const { data, error } = useAttachmentContent(attachment);
  const view = useAttachmentBlob(attachment, true);
  if (blockingError(error, data)) return <QueryError error={error} what="File" compact />;
  if (!view) return <div className="skeleton h-40" />;
  return <img src={view} alt={attachment.filename} className="mx-auto max-w-full" />;
}

function AudioFile({ attachment }: { attachment: Attachment }) {
  const { data, error } = useAttachmentContent(attachment);
  const sound = useAttachmentBlob(attachment, true);
  const [unplayable, setUnplayable] = useState(false);
  if (blockingError(error, data)) return <QueryError error={error} what="File" compact />;
  if (!sound || unplayable)
    return (
      <p className="text-fg-2" role="status">
        {unplayable
          ? "This browser cannot play this file. Download it to listen to it."
          : `Loading ${formatBytes(attachment.size)}…`}
      </p>
    );
  return (
    // eslint-disable-next-line jsx-a11y/media-has-caption -- a recording someone attached comes without captions
    <audio
      controls
      src={sound}
      aria-label={attachment.filename}
      className="w-full"
      // An error later on, in a damaged part, leaves the player with what came before it.
      onError={(e) => setUnplayable(e.currentTarget.readyState === 0)}
    />
  );
}

const headOf = (file: Attachment): { icon: IconName; title: string } =>
  isImage(file)
    ? { icon: "image", title: "Image" }
    : isAudio(file)
      ? { icon: "play", title: "Recording" }
      : { icon: "file", title: "Content" };

/** A file, read in the browser: its text, formatted or as written (`?view=source`), its image or its sound. */
export function AttachmentView({ attachment, crumbs }: { attachment: Attachment; crumbs: Crumb[] }) {
  const [params, setParams] = useSearchParams();
  const { fail } = useActionToast();
  const source = params.get("view") === "source";
  const download = (
    <button type="button" className="btn" onClick={() => void downloadAttachment(attachment).catch(fail)}>
      <Icon name="download" className="size-4" />
      Download
    </button>
  );
  if (!isShown(attachment))
    return (
      <>
        <PageHeader crumbs={crumbs} title={attachment.filename} subtitle={describeFile(attachment)} />
        <EmptyState
          icon="file"
          title="No preview for this type of file"
          message="Download it to open it on your computer."
          action={download}
        />
      </>
    );
  return (
    <>
      <PageHeader
        crumbs={crumbs}
        title={attachment.filename}
        subtitle={describeFile(attachment)}
        actions={
          <>
            {FORMATTED[attachment.content_type] && (
              <button
                type="button"
                className="btn"
                onClick={() => setParams(source ? {} : { view: "source" }, { replace: true })}
              >
                {source ? "View formatted" : "View source"}
              </button>
            )}
            {download}
          </>
        }
      />
      <div className="card">
        <PanelHead {...headOf(attachment)} />
        <div className="px-4 py-5">
          {isImage(attachment) ? (
            <ImageFile attachment={attachment} />
          ) : isAudio(attachment) ? (
            <AudioFile key={attachment.id} attachment={attachment} />
          ) : (
            <TextFile attachment={attachment} source={source} />
          )}
        </div>
      </div>
    </>
  );
}
