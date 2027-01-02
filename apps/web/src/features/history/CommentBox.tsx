import { type FormEvent, type ReactNode, useRef, useState } from "react";
import { LIMITS, tooLong } from "../../shared/api/limits";
import { describeError } from "../../shared/api/errors";
import type { TextFiles } from "../../shared/lib/fileLinks";
import { focusIfLost } from "../../shared/lib/focus";
import { nowMs } from "../../shared/lib/orgDate";
import { MarkdownField } from "../../shared/ui/MarkdownField";
import { useUnsavedGuard } from "../../shared/ui/useUnsavedGuard";
import { useActors, useMentionOptions } from "../tasks";
import { useAddComment } from "./api";

/** Nobody is typing once nothing was typed for this long. */
const PAUSE_MS = 1_000;
const pause = () => new Promise((done) => setTimeout(done, 200));

/** Shows what records a comment: `write` puts it into the text, and nothing is sent while it is busy. */
export type Recorder = (box: {
  write: (paragraph: string) => Promise<void>;
  onBusy: (busy: boolean) => void;
}) => ReactNode;

/**
 * Writes a comment on a task or a page, in markdown, with Write and Preview tabs and the buttons that format: it goes to the top
 * of its comments. Typing `#` and a word offers tasks and pages to mention, and `@` the
 * agents to call (`agents`: their ids); a file chosen, dropped or pasted is attached to the task and named in the text. Ctrl or ⌘ + Enter sends it. Leaving
 * the page with a comment not sent asks first. `recorder`: what records a comment instead of typing it.
 */
export function CommentBox({
  taskId,
  files,
  agents,
  recorder,
  project,
}: {
  taskId: number;
  files?: TextFiles;
  agents?: number[];
  recorder?: Recorder;
  /** Whose pages can be mentioned. */
  project?: number | null;
}) {
  const [recording, setRecording] = useState(false);
  /** When something was typed last, and whether a character is being put together, as Vietnamese keyboards do. */
  const typing = useRef({ last: 0, composing: false });
  const writer = useRef<(paragraph: string) => void>(null);
  const [body, setBody] = useState("");
  const form = useRef<HTMLFormElement>(null);
  const add = useAddComment(taskId);
  const { data: actors } = useActors();
  const called = agents?.flatMap((id) => actors?.find((a) => a.id === id) ?? []);
  const mentions = { ...useMentionOptions(project), agents: called?.map((a) => ({ id: a.id, title: a.name })) };
  const over = tooLong(body, LIMITS.comment);
  // A file still being uploaded, or a recording, is about to be named in the text.
  const empty = !body.trim() || !!over || !!files?.adding || recording;
  const guard = useUnsavedGuard(!!body.trim());

  /** What was recorded, once nobody is typing here: it would land in the middle of a word. */
  async function write(paragraph: string) {
    while (form.current && (typing.current.composing || nowMs() - typing.current.last < PAUSE_MS)) await pause();
    const box = form.current?.querySelector("textarea") ?? null;
    // The buttons of the recorder are about to go, with the focus: then it goes on to the text.
    if (form.current?.contains(document.activeElement)) box?.focus({ preventScroll: true });
    else focusIfLost(box);
    writer.current?.(paragraph);
  }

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
        placeholder="Write a comment (markdown; # mentions a task or a page, @ calls an agent)…"
        // As the editor of a description: as high as its text.
        className="input max-h-[70vh] min-h-16 resize-y py-2 [field-sizing:content]"
        rows={2}
        value={body}
        mentions={mentions}
        files={files}
        quietToolbar
        writer={writer}
        onChange={(text) => {
          typing.current.last = nowMs();
          setBody(text);
        }}
        onCompositionStart={() => (typing.current.composing = true)}
        onCompositionEnd={() => (typing.current.composing = false)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) submit();
        }}
      />
      {over && <p className="text-[13px] text-danger">{over}</p>}
      {add.error && <p className="text-[13px] text-danger">Could not comment. {describeError(add.error)}</p>}
      <div className="flex flex-wrap items-center justify-end gap-3">
        {recorder?.({ write, onBusy: setRecording })}
        <span className="text-xs text-muted">
          <span className="max-sm:hidden">Ctrl+Enter to send · </span>
          {body.length.toLocaleString("en-US")}/{LIMITS.comment.toLocaleString("en-US")}
        </span>
        <button type="submit" className="btn btn-primary btn-sm" disabled={empty || add.isPending}>
          {add.isPending ? "Commenting…" : "Comment"}
        </button>
      </div>
      {guard}
    </form>
  );
}
