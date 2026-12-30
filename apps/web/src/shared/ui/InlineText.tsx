import { type KeyboardEvent, useEffect, useRef, useState } from "react";
import { versionConflict } from "../api/http";
import { tooLong } from "../api/limits";
import type { TextFiles } from "../lib/fileLinks";
import { ConfirmDialog } from "./ConfirmDialog";
import { MarkdownField } from "./MarkdownField";
import type { Mentions } from "./useOffer";
import { useActionToast } from "./Toast";
import { useUnsavedGuard } from "./useUnsavedGuard";

interface Props<T extends { version: number }> {
  /** The saved object the text belongs to, as its query has it now. */
  saved: T;
  /** "task" or "project", for the message of a conflict. */
  what: string;
  /** What the text is, "Title": its label. */
  name: string;
  textOf: (saved: T) => string;
  /** Saves the text, based on `version`. */
  save: (version: number, text: string) => Promise<unknown>;
  /** A save is on its way. */
  saving: boolean;
  max: number;
  /** What the editor opens with, instead of the saved text: not saved until the person saves it. */
  draft?: string;
  /** What to know before saving, above the field. */
  note?: string;
  /** One line that cannot be empty, instead of a markdown text. */
  line?: boolean;
  /** What a markdown text can mention, and the files it can name. */
  mentions?: Mentions;
  files?: TextFiles;
  /** A quiet button that writes something into a markdown text: `add` gives what comes at its end, null when it is
   * there already, and the button hides. */
  offer?: { label: string; add: (text: string) => string | null };
  onClose: () => void;
}

/**
 * Edits one text of a versioned object in place. Enter saves a line, Ctrl or ⌘ with Enter a markdown text; Escape
 * cancels, after asking when a markdown text was changed. If someone else changed the object meanwhile, the text typed stays, with theirs shown above it: saving again
 * replaces it. Leaving the page with unsaved text asks first.
 */
export function InlineText<T extends { version: number }>(props: Props<T>) {
  const {
    saved,
    what,
    name,
    textOf,
    save: send,
    saving,
    max,
    draft,
    note,
    line = false,
    mentions,
    files,
    offer,
    onClose,
  } = props;
  const { toast, fail } = useActionToast();
  // The object as it was when the editor opened: a save is based on its version, so a change saved by someone else in
  // the meantime (and refetched behind the editor) is a conflict, not silently replaced.
  const [base, setBase] = useState(() => ({ version: saved.version, text: textOf(saved) }));
  const [text, setText] = useState(draft ?? base.text);
  const [error, setError] = useState("");
  // Their text, after a save refused because the object had changed; the next save is based on the new version.
  const [theirs, setTheirs] = useState<string | null>(null);
  const dirty = text !== base.text;
  // Something else of the object changed (a project's agents were paused): no conflict with this text.
  if (saved.version > base.version && textOf(saved) === base.text) setBase({ ...base, version: saved.version });
  const guard = useUnsavedGuard(dirty);
  const id = `inline-${name.toLowerCase()}`;

  // The field is off while its text is sent: after a refusal the focus goes back to it.
  const sent = useRef(false);
  useEffect(() => {
    if (sent.current && !saving && document.activeElement === document.body) document.getElementById(id)?.focus();
    sent.current = saving;
  }, [id, saving]);
  // Escape is pressed by habit, and a long text cannot be typed again: it asks first.
  const [discarding, setDiscarding] = useState(false);

  /** Says what is wrong with the text, in the field. */
  function refuse(problem: string) {
    setError(problem);
    document.getElementById(id)?.focus();
  }

  // A file still being uploaded is about to be named in the text.
  const busy = saving || !!files?.adding;

  const offered = offer?.add(text) ?? null;

  // What was added at the end is shown, and the focus is there: the button that was pressed is gone.
  const added = useRef(false);
  useEffect(() => {
    if (!added.current) return;
    added.current = false;
    const field = document.getElementById(id) as HTMLTextAreaElement;
    field.focus();
    field.setSelectionRange(text.length, text.length);
    field.scrollTop = field.scrollHeight;
  }, [id, text]);

  /** Writes it at the end, through the browser's undo where it can. */
  function addOffered(addition: string) {
    added.current = true;
    const field = document.getElementById(id) as HTMLTextAreaElement | null;
    field?.focus();
    field?.setSelectionRange(text.length, text.length);
    // Behind the preview the field takes no focus, and the browser would write nowhere.
    const typed =
      document.activeElement === field &&
      typeof document.execCommand === "function" &&
      document.execCommand("insertText", false, addition);
    if (!typed) setText(text + addition);
  }

  async function save() {
    if (busy) return;
    const value = line ? text.trim() : text;
    if (line && !value) return refuse(`${name} is required.`);
    const over = tooLong(value, max);
    if (over) return refuse(over);
    if (!dirty) return onClose();
    try {
      await send(base.version, value).catch((err: unknown) => {
        // The same, not refetched yet: saved once more, on the version it has now.
        const current = versionConflict<T>(err);
        if (!current || textOf(current) !== base.text) throw err;
        return send(current.version, value);
      });
    } catch (err) {
      const current = versionConflict<T>(err);
      if (current) {
        setTheirs(textOf(current));
        setBase({ version: current.version, text: textOf(current) });
      } else fail(err);
      return;
    }
    toast(`${name} saved`);
    onClose();
  }

  const shared = {
    id,
    value: text,
    // Only a line is cut as it is typed: a browser cuts a pasted description at maxLength without a word.
    maxLength: line ? max : undefined,
    autoFocus: true,
    "aria-label": name,
    "aria-invalid": !!error,
    "aria-describedby": [note && `${id}-note`, error && `${id}-error`].filter(Boolean).join(" ") || undefined,
    disabled: saving,
    className: `input ${line ? "text-lg font-semibold" : "max-h-[70vh] min-h-40 [field-sizing:content]"}`,
    onKeyDown: (e: KeyboardEvent) => {
      // Escape or Enter of an input method (a word being composed) is not for the editor.
      if (e.nativeEvent.isComposing) return;
      if (e.key === "Escape") {
        e.preventDefault();
        if (dirty && !line) setDiscarding(true);
        else onClose();
      } else if (e.key === "Enter" && (e.metaKey || e.ctrlKey)) {
        e.preventDefault();
        void save();
      }
    },
  };
  return (
    <form
      noValidate
      aria-label={`Edit ${name.toLowerCase()}`}
      className="flex w-full flex-col gap-2"
      onSubmit={(e) => {
        e.preventDefault();
        void save();
      }}
    >
      {note && (
        <p id={`${id}-note`} className="text-[13px] text-fg-2">
          {note}
        </p>
      )}
      {theirs !== null && (
        <div role="alert" className="rounded-lg border border-warning/30 bg-warning-soft px-3 py-2 text-[13px]">
          <p className="font-medium text-warning">Someone else changed this {what} while you were editing.</p>
          <p className="mt-1 break-words whitespace-pre-wrap text-fg-2">
            Theirs: {theirs || <span className="text-muted">empty</span>}
          </p>
          <p className="mt-1 text-fg-2">Save to replace it with yours, or cancel to keep theirs.</p>
        </div>
      )}
      {line ? (
        <input
          {...shared}
          onChange={(e) => {
            setText(e.target.value);
            setError("");
          }}
        />
      ) : (
        <MarkdownField
          {...shared}
          mentions={mentions}
          files={files}
          onChange={(value) => {
            setText(value);
            if (!tooLong(value, max)) setError("");
          }}
        />
      )}
      {error && (
        <p id={`${id}-error`} className="field-error">
          {error}
        </p>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <button type="submit" className="btn btn-primary btn-sm" disabled={busy}>
          Save
        </button>
        <button type="button" className="btn btn-sm" onClick={onClose}>
          Cancel
        </button>
        {offer && offered !== null && (
          <button type="button" className="btn btn-ghost btn-sm" disabled={saving} onClick={() => addOffered(offered)}>
            {offer.label}
          </button>
        )}
        <span className="ml-auto text-xs text-muted">
          {line ? "Enter" : "Ctrl+Enter"} to save · Esc to cancel
          {!line && ` · ${text.length.toLocaleString("en-US")}/${max.toLocaleString("en-US")}`}
        </span>
      </div>
      <ConfirmDialog
        open={discarding}
        title="Discard your changes?"
        message="What you typed here will be lost."
        confirmText="Discard"
        cancelText="Keep editing"
        onConfirm={onClose}
        onCancel={() => setDiscarding(false)}
      />
      {guard}
    </form>
  );
}
