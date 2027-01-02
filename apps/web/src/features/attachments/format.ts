import { formatBytes, formatDateTime } from "../../shared/lib/format";
import type { Attachment } from "./types";

export const isImage = (a: Attachment) => a.content_type.startsWith("image/");
export const isAudio = (a: Attachment) => a.content_type.startsWith("audio/");

/** Whether its page shows the file. A PDF is only downloaded: the browser's viewer would need a frame or a plugin,
 * which this app's pages do not allow. */
export const isShown = (a: Attachment) => a.content_type !== "application/pdf";

/** The page of a file. */
export const fileHref = (a: Pick<Attachment, "task_id" | "id">) => `/tasks/${a.task_id}/files/${a.id}`;

/** The types whose own name says little; the others are shown in capitals (PNG, CSV). */
const TYPE_NAMES: Record<string, string> = {
  "text/plain": "Text",
  "text/markdown": "Markdown",
  "audio/mpeg": "MP3",
  "audio/mp4": "M4A",
};

/** Its size, type and date, in one line. */
export const describeFile = (a: Attachment) =>
  `${formatBytes(a.size)} · ${TYPE_NAMES[a.content_type] ?? a.content_type.split("/")[1]?.toUpperCase()} · ${formatDateTime(a.created_at)}`;
