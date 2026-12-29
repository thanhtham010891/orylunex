import { type FormEvent, useRef, useState } from "react";
import { LIMITS, tooLong } from "../../shared/api/limits";
import { describeError } from "../../shared/api/errors";
import type { TextFiles } from "../../shared/lib/fileLinks";
import { MarkdownField } from "../../shared/ui/MarkdownField";
import { useUnsavedGuard } from "../../shared/ui/useUnsavedGuard";
import { useActors, useMentionOptions } from "../tasks";
import { useAddComment } from "./api";

/**
 * Writes a comment on a task, in markdown, with Write and Preview tabs and the buttons that format: it goes to the top
 * of its comments. Typing `#` and a word offers tasks to mention, and `@` the
 * agents to call (`agents`: their ids); a file chosen, dropped or pasted is attached to the task and named in the text. Ctrl or ⌘ + Enter sends it. Leaving
 * the page with a comment not sent asks first.
 */
export function CommentBox({ taskId, files, agents }: { taskId: number; files?: TextFiles; agents?: number[] }) {
  const [body, setBody] = useState("");
  const form = useRef<HTMLFormElement>(null);
  const add = useAddComment(taskId);
  const { data: actors } = useActors();
  const called = agents?.flatMap((id) => actors?.find((a) => a.id === id) ?? []);
  const mentions = { ...useMentionOptions(), agents: called?.map((a) => ({ id: a.id, title: a.name })) };
  const over = tooLong(body, LIMITS.comment);
  // A file still being uploaded is about to be named in the text.
  const empty = !body.trim() || !!over || !!files?.adding;
  const guard = useUnsavedGuard(!!body.trim());

  function submit(event?: FormEvent) {
    event?.preventDefault();
    if (empty || add.isPending) return;
    add.mutate(body, {
      onSuccess: () => {
        setBody((now) => (now === body ? "" : now)); // not what was typed while it was sent
        // The button is off again, and would drop the focus: to the box, for the next comment.
        const box = form.current?.querySelector("textarea");
        box?.style.removeProperty("height"); // one dragged by hand no longer follows its text
        box?.focus();
      },
    });
  }

  return (
    <form ref={form} onSubmit={submit} className="mb-4 grid gap-2">
      <MarkdownField
        aria-label="Comment"
        placeholder="Write a comment (markdown; # mentions a task, @ calls an agent)…"
        // As the editor of a description: as high as its text.
        className="input max-h-[70vh] min-h-16 resize-y py-2 [field-sizing:content]"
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
      <div className="flex items-center justify-end gap-3">
        <span className="text-xs text-muted">
          Ctrl+Enter to send · {body.length.toLocaleString("en-US")}/{LIMITS.comment.toLocaleString("en-US")}
        </span>
        <button type="submit" className="btn btn-primary btn-sm" disabled={empty || add.isPending}>
          {add.isPending ? "Commenting…" : "Comment"}
        </button>
      </div>
      {guard}
    </form>
  );
}
