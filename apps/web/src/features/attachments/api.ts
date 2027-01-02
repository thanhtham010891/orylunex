import { queryOptions, useMutation, useQuery } from "@tanstack/react-query";
import { useEffect, useState } from "react";
import { json, request, send } from "../../shared/api/http";
import { keys, useInvalidateAll } from "../../shared/api/keys";
import type { Attachment, FileLimits } from "./types";

export const attachmentsApi = {
  list: (taskId: number) => json<Attachment[]>(`/api/tasks/${taskId}/attachments`),
  upload(taskId: number, file: File) {
    const body = new FormData();
    body.append("file", file);
    return json<Attachment>(`/api/tasks/${taskId}/attachments`, { method: "POST", body });
  },
  remove: (taskId: number, id: number) => request(`/api/tasks/${taskId}/attachments/${id}`, send("DELETE")),
  /** The bytes, fetched like everything else, so with the sign-in key: an address of them would not open by itself. */
  content: async (a: Pick<Attachment, "task_id" | "id">, signal?: AbortSignal) =>
    (await request(`/api/tasks/${a.task_id}/attachments/${a.id}/content`, { signal })).blob(),
};

export const attachmentsQuery = (taskId: number) =>
  queryOptions({ queryKey: keys.attachments(taskId), queryFn: () => attachmentsApi.list(taskId) });
export const useAttachments = (taskId: number) => useQuery(attachmentsQuery(taskId));

/** The most bytes one file may have, set in `config.toml`. Read again when everything is, as the server may have started
 * again with others. */
export const useFileLimits = () =>
  useQuery({
    queryKey: keys.attachmentLimits,
    queryFn: () => json<FileLimits>("/api/attachment-limits"),
    staleTime: Infinity,
  });

type Place = Pick<Attachment, "task_id" | "id">;

/** The bytes of an attachment, read while `wanted`. They never change, so once here they are not read again, not even
 * when everything is refreshed: a recording being played would start over. */
export const useAttachmentContent = ({ task_id, id }: Place, wanted = true) =>
  useQuery({
    queryKey: keys.attachmentContent(task_id, id),
    queryFn: ({ signal }) => attachmentsApi.content({ task_id, id }, signal),
    enabled: wanted,
    staleTime: (query) => (query.state.data ? "static" : Infinity),
  });

/** The text of a text file, without its byte-order mark. */
export const useAttachmentText = ({ task_id, id }: Place) =>
  useQuery({
    queryKey: keys.attachmentContent(task_id, id, "text"),
    queryFn: async ({ signal }) => (await attachmentsApi.content({ task_id, id }, signal)).text(),
    staleTime: Infinity,
  });

/**
 * A `blob:` address of an attachment's bytes, read while `wanted`; null until they are here, or when they cannot be
 * (the row shows an icon, and its download says what is wrong). Read as a query, so that refreshing everything after
 * signing in again reads an image its ended session was refused.
 */
export function useAttachmentBlob({ task_id, id }: Place, wanted: boolean) {
  const { data: blob } = useAttachmentContent({ task_id, id }, wanted);
  const [url, setUrl] = useState<string | null>(null);
  useEffect(() => {
    if (!wanted || !blob) return;
    const made = URL.createObjectURL(blob);
    setUrl(made);
    return () => {
      URL.revokeObjectURL(made);
      setUrl(null);
    };
  }, [blob, wanted]);
  return url;
}

/** How long the browser may take to start saving a file before its bytes are let go. */
const SAVE_WITHIN_MS = 60_000;

/** Saves an attachment on this computer, under its name. */
export async function downloadAttachment(attachment: Attachment) {
  const url = URL.createObjectURL(await attachmentsApi.content(attachment));
  const link = document.createElement("a");
  link.href = url;
  link.download = attachment.filename;
  link.click();
  setTimeout(() => URL.revokeObjectURL(url), SAVE_WITHIN_MS);
}

export function useAttachmentMutations(taskId: number) {
  const invalidate = useInvalidateAll();
  return {
    upload: useMutation({
      mutationFn: (file: File) => attachmentsApi.upload(taskId, file),
      onSettled: invalidate,
      networkMode: "always", // without a network it fails and says so, rather than wait for one; this machine needs none
    }),
    remove: useMutation({ mutationFn: (id: number) => attachmentsApi.remove(taskId, id), onSettled: invalidate }),
  };
}
