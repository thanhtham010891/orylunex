import { useEffect, useRef, useState } from "react";
import { describeError } from "../../shared/api/errors";
import { LIMITS } from "../../shared/api/limits";
import { formatBytes } from "../../shared/lib/format";
import { useActionToast } from "../../shared/ui/Toast";
import { useAttachmentMutations, useAttachments, useFileLimits } from "./api";
import { ATTACHMENT_EXTENSIONS, AUDIO_EXTENSIONS, type Attachment, type FileLimits } from "./types";

/** The files that can be chosen, for an `<input>`. */
export const ACCEPT = ATTACHMENT_EXTENSIONS.map((e) => `.${e}`).join(",");

/** Checks done again by the server; here only for a quick, friendly message. `limits` may not be known yet. */
function precheck(file: File, limits?: FileLimits): string | null {
  const ext = file.name.split(".").slice(1).pop()?.toLowerCase() ?? "";
  const limit = AUDIO_EXTENSIONS.includes(ext) ? limits?.audio : limits?.file;
  if (!ATTACHMENT_EXTENSIONS.includes(ext)) return `"${file.name}": file type not allowed.`;
  if (file.size === 0) return `"${file.name}" is empty.`;
  if (limit && file.size > limit) return `"${file.name}" is larger than ${formatBytes(limit)}.`;
  return null;
}

/**
 * Uploads files to a task or a page, telling the user how each went. `upload` returns those that were stored; `uploading` is the
 * name of the one being sent.
 */
export function useUploads(taskId: number) {
  const { data: attachments = [] } = useAttachments(taskId);
  const { data: limits } = useFileLimits();
  // The newest: an upload may have begun before they were known.
  const known = useRef(limits);
  useEffect(() => {
    known.current = limits;
  }, [limits]);
  const { upload: send } = useAttachmentMutations(taskId);
  const { toast } = useActionToast();
  const [uploading, setUploading] = useState<string | null>(null);

  // Files waiting to be sent, and whether a run sends them: files dropped or chosen during a run join it, so they go
  // one at a time and the limit counts all of them.
  const queue = useRef<{ file: File; done: (stored: Attachment | null) => void }[]>([]);
  const running = useRef(false);

  async function run() {
    if (running.current) return;
    running.current = true;
    let room = LIMITS.attachmentsPerTask - attachments.length;
    for (let next = queue.current.shift(); next; next = queue.current.shift()) {
      const { file, done } = next;
      const problem =
        room <= 0 ? `At most ${LIMITS.attachmentsPerTask} files can be attached.` : precheck(file, known.current);
      if (problem) {
        toast(problem, { type: "error" });
        done(null);
        continue;
      }
      setUploading(file.name);
      try {
        const stored = await send.mutateAsync(file);
        room -= 1;
        toast(`Uploaded "${file.name}"`);
        done(stored);
      } catch (err) {
        toast(`${file.name}: ${describeError(err)}`, { type: "error" });
        done(null);
      }
    }
    running.current = false;
    setUploading(null);
  }

  async function upload(files: File[]): Promise<Attachment[]> {
    const sent = files.map((file) => new Promise<Attachment | null>((done) => queue.current.push({ file, done })));
    void run();
    return (await Promise.all(sent)).filter((stored) => stored !== null);
  }

  return { upload, uploading };
}
