import { type FormEvent, useRef, useState } from "react";
import { LIMITS, tooLong } from "../../shared/api/limits";
import { describeError } from "../../shared/api/errors";
import type { TextFiles } from "../../shared/lib/fileLinks";
import { MarkdownField } from "../../shared/ui/MarkdownField";
import { useUnsavedGuard } from "../../shared/ui/useUnsavedGuard";
import { useMentionOptions } from "../tasks";
import { useAddComment } from "./api";

/**
 * Writes a comment on a task, in markdown, with Write and Preview tabs and the buttons that format: it goes to the top
 * of its comments. Typing `#` and a word offers tasks to mention; a file
 * chosen, dropped or pasted is attached to the task and named in the text. Ctrl or ⌘ + Enter sends it. Leaving
 * the page with a comment not sent asks first.
 */
export function CommentBox({ taskId, files }: { taskId: number; files?: TextFiles }) {
  const [body, setBody] = useState("");
  const form = useRef<HTMLFormElement>(null);
  const add = useAddComment(taskId);
  const mentions = useMentionOptions();
  const over = tooLong(body, LIMITS.comment);
  // A file still being uploaded is about to be named in the text.
  const empty = !body.trim() || !!over || !!files?.adding;
  const guard = useUnsavedGuard(!!body.trim());

  function submit(event?: FormEvent) {
    event?.preventDefault();
    if (empty || add.isPending) return;
    add.mutate(body, {
      onSuccess: () => {
        setBody("");
        // The button is off again, and would drop the focus: to the box, for the next comment.
        form.current?.querySelector("textarea")?.focus();
      },
    });
  }

  return (
    <form ref={form} onSubmit={submit} className="mb-4 grid gap-2">
      <MarkdownField
        aria-label="Comment"
        placeholder="Write a comment (markdown; # mentions a task)…"
        className="input min-h-16 resize-y py-2 text-[13px]"
        rows={2}
        value={body}
        mentions={mentions}
        files={files}
        quietToolbar
        onChange={setBody}
        onKeyDown={(e) => {
          if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) submit();
        }}
      />
      {over && <p className="text-[13px] text-danger">{over}</p>}
      {add.error && <p className="text-[13px] text-danger">Could not comment. {describeError(add.error)}</p>}
      <div className="flex justify-end">
        <button type="submit" className="btn btn-primary btn-sm" disabled={empty || add.isPending}>
          {add.isPending ? "Commenting…" : "Comment"}
        </button>
      </div>
      {guard}
    </form>
  );
}
