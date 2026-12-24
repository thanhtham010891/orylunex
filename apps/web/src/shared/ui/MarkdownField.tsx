import {
  Suspense,
  lazy,
  useEffect,
  useId,
  useLayoutEffect,
  useRef,
  useState,
  type ComponentProps,
  type KeyboardEvent,
  type ReactNode,
} from "react";
import type { TextFiles } from "../lib/fileLinks";
import { applyEdit, formatText, type Format } from "../lib/markdownFormat";
import { mentionAt } from "../lib/mentions";
import { FilePicker } from "./FilePicker";
import { Icon } from "./Icon";
import { MentionList, type MentionOption } from "./MentionList";
import { useFilesInText } from "./useFilesInText";

// Only loaded once the preview is opened: the form pages stay without the markdown library. Marked pure, so that the
// tasks barrel of the first visit does not keep this module (see Markdown.tsx).
const Markdown = /* @__PURE__ */ lazy(() => import("./Markdown").then((m) => ({ default: m.Markdown })));

const BUTTONS: { format: Format; label: string; face: ReactNode }[] = [
  { format: "bold", label: "Bold (Ctrl+B)", face: <span className="font-bold">B</span> },
  { format: "italic", label: "Italic (Ctrl+I)", face: <span className="font-serif italic">I</span> },
  { format: "code", label: "Code", face: <span className="font-mono text-[11px]">{"<>"}</span> },
  { format: "link", label: "Link", face: <Icon name="link" className="size-3.5" /> },
  { format: "bullets", label: "Bulleted list", face: <Icon name="list" className="size-3.5" /> },
  { format: "numbers", label: "Numbered list", face: <span className="text-[11px] font-semibold">1.</span> },
  { format: "tasks", label: "Task list", face: <Icon name="checklist" className="size-3.5" /> },
];

const KEYS: Record<string, Format> = { b: "bold", i: "italic" };

/** What a mention typed (`#chec`) offers: `onQuery` gets the text after `#` (null when none is typed), and `options`
 * are the tasks found for it. */
export interface Mentions {
  options: MentionOption[];
  onQuery: (query: string | null) => void;
}

const QUIET = "opacity-0 group-focus-within/md:opacity-100 max-md:opacity-100 pointer-coarse:opacity-100";

type Props = Omit<ComponentProps<"textarea">, "value" | "onChange"> & {
  value: string;
  onChange: (value: string) => void;
  mentions?: Mentions;
  /** The files the text can name: a paperclip offers them, and one dropped or pasted here is uploaded and named. */
  files?: TextFiles;
  /** The format buttons show only while the field has the focus or text (always on a touch screen): for a box that
   * waits on the page, like a comment's. */
  quietToolbar?: boolean;
};

/**
 * A textarea for markdown, with Write and Preview tabs and buttons that format the
 * selection. A button's change goes through the browser's undo where it can. The textarea stays mounted behind the
 * preview, so its label, its error and what Ctrl+Z undoes stay. With `mentions`, typing `#` and a word offers tasks to
 * mention (a combobox: the arrows choose, Enter, Tab or a click writes `#12`). With `files`, a file is
 * named as `[name](attachment:12)`.
 */
export function MarkdownField({
  value,
  onChange,
  onKeyDown,
  disabled,
  mentions,
  files,
  quietToolbar,
  ...textarea
}: Props) {
  const area = useRef<HTMLTextAreaElement>(null);
  const base = useId();
  const [preview, setPreview] = useState(false);
  const quiet = quietToolbar && !value ? QUIET : "";
  // A value changed while previewing was changed by the form (a comment sent clears it): writing comes back.
  const [previewed, setPreviewed] = useState(value);
  if (value !== previewed) {
    setPreviewed(value);
    if (preview) setPreview(false);
  }
  // The selection to restore once React has rendered a value changed without the browser's undo.
  const pending = useRef<[number, number] | null>(null);
  const [caret, setCaret] = useState<number | null>(null);
  const [active, setActive] = useState(0);
  // The mention whose offer Escape closed: closed until another one is typed.
  const [closedAt, setClosedAt] = useState<number | null>(null);
  const typing = mentions && caret !== null ? mentionAt(value, caret) : null;
  const query = typing && typing.query && typing.start !== closedAt ? typing.query : null;
  const offered = query !== null ? (mentions?.options ?? []) : [];
  // The options can change under the arrows: the row chosen stays in the list.
  const at = Math.min(active, Math.max(offered.length - 1, 0));
  const onQuery = mentions?.onQuery;
  useEffect(() => {
    onQuery?.(query);
  }, [onQuery, query]);

  useLayoutEffect(() => {
    if (!pending.current) return;
    area.current?.setSelectionRange(...pending.current);
    pending.current = null;
  }, [value]);

  const named = useFilesInText({ area, files, disabled, onChange, select: pending });

  function format(kind: Format) {
    const el = area.current;
    if (!el) return;
    const edit = formatText(value, el.selectionStart, el.selectionEnd, kind);
    el.focus();
    el.setSelectionRange(edit.from, edit.to);
    // insertText keeps the change in the browser's undo; where it is missing, the value is set and the undo lost.
    const typed = typeof document.execCommand === "function" && document.execCommand("insertText", false, edit.insert);
    if (typed) el.setSelectionRange(...edit.select);
    else {
      pending.current = edit.select;
      onChange(applyEdit(value, edit));
    }
  }

  /** Writes `#12 ` over the mention typed, through the browser's undo where it can. */
  function mention(option: MentionOption) {
    const el = area.current;
    if (!el || !typing || caret === null) return;
    const insert = `#${option.id} `;
    el.focus();
    el.setSelectionRange(typing.start, caret);
    const typed = typeof document.execCommand === "function" && document.execCommand("insertText", false, insert);
    if (!typed) {
      pending.current = [typing.start + insert.length, typing.start + insert.length];
      onChange(value.slice(0, typing.start) + insert + value.slice(caret));
    }
    setCaret(typing.start + insert.length);
  }

  function keys(e: KeyboardEvent<HTMLTextAreaElement>) {
    const chosen = offered[at];
    if (offered.length && (e.key === "ArrowDown" || e.key === "ArrowUp")) {
      e.preventDefault();
      setActive((at + (e.key === "ArrowDown" ? 1 : offered.length - 1)) % offered.length);
      return;
    }
    if (chosen && (e.key === "Enter" || e.key === "Tab") && !e.shiftKey && !e.ctrlKey && !e.metaKey) {
      e.preventDefault();
      mention(chosen);
      return;
    }
    if (offered.length && e.key === "Escape") {
      e.preventDefault();
      e.stopPropagation();
      setClosedAt(typing?.start ?? null);
      return;
    }
    const kind = KEYS[e.key.toLowerCase()];
    if (kind && (e.ctrlKey || e.metaKey) && !e.shiftKey && !e.altKey) {
      e.preventDefault();
      format(kind);
      return;
    }
    onKeyDown?.(e);
  }

  const tab = (shows: boolean, name: string) => (
    <button
      type="button"
      role="tab"
      id={`${base}-${name}-tab`}
      aria-controls={`${base}-${name}`}
      aria-selected={preview === shows}
      tabIndex={preview === shows ? 0 : -1}
      className="-mb-px cursor-pointer border-b-2 border-transparent px-2 py-1 text-xs font-semibold text-fg-2 hover:text-fg aria-selected:border-primary aria-selected:text-fg"
      onClick={() => setPreview(shows)}
      onKeyDown={(e) => {
        if (e.key !== "ArrowLeft" && e.key !== "ArrowRight") return;
        e.preventDefault();
        setPreview(!preview);
        document.getElementById(`${base}-${preview ? "write" : "preview"}-tab`)?.focus();
      }}
    >
      {name === "write" ? "Write" : "Preview"}
    </button>
  );

  return (
    <div
      ref={named.root}
      data-takes-files={files ? "" : undefined}
      className="group/md flex flex-col gap-1.5"
      onDragOver={named.onDragOver}
      onDragLeave={named.onDragLeave}
      onDrop={named.onDrop}
    >
      <div className="flex min-h-8 flex-wrap items-end justify-between gap-2 border-b border-line">
        <div role="tablist" aria-label="Write or preview" className="flex">
          {tab(false, "write")}
          {tab(true, "preview")}
        </div>
        {!preview && (
          <div role="toolbar" aria-label="Format" className={`flex flex-wrap items-center gap-0.5 pb-0.5 ${quiet}`}>
            {BUTTONS.map((b) => (
              <button
                key={b.format}
                type="button"
                className="btn btn-ghost btn-icon size-7 text-fg-2"
                aria-label={b.label}
                title={b.label}
                disabled={disabled}
                // The textarea keeps its selection: a click would move the focus first.
                onMouseDown={(e) => e.preventDefault()}
                onClick={() => format(b.format)}
              >
                {b.face}
              </button>
            ))}
            {files && (
              <FilePicker files={files} disabled={disabled} onPick={(f) => named.name([f])} onUpload={named.upload} />
            )}
          </div>
        )}
      </div>
      <div
        role="tabpanel"
        id={`${base}-write`}
        aria-labelledby={`${base}-write-tab`}
        hidden={preview}
        className="relative"
      >
        <textarea
          {...textarea}
          ref={area}
          value={value}
          disabled={disabled}
          className={`${textarea.className ?? ""} w-full ${named.dragging ? "border-primary bg-primary-soft" : ""}`}
          {...(mentions && {
            role: "combobox",
            "aria-autocomplete": "list" as const,
            "aria-expanded": offered.length > 0,
            "aria-controls": `${base}-mentions`,
            "aria-activedescendant": offered[at] ? `${base}-mentions-${at}` : undefined,
          })}
          onChange={(e) => {
            onChange(e.target.value);
            setCaret(e.target.selectionStart);
            setActive(0);
            setClosedAt(null);
          }}
          onSelect={(e) => setCaret(e.currentTarget.selectionStart)}
          onBlur={(e) => {
            setCaret(null);
            textarea.onBlur?.(e);
          }}
          onKeyDown={keys}
          onPaste={named.onPaste}
        />
        {mentions && (
          <MentionList id={`${base}-mentions`} offered={offered} at={at} onPoint={setActive} onChoose={mention} />
        )}
      </div>
      {files?.adding && (
        <p className="text-xs text-muted" role="status">
          Uploading “{files.adding}”…
        </p>
      )}
      {preview && (
        <div
          role="tabpanel"
          id={`${base}-preview`}
          aria-labelledby={`${base}-preview-tab`}
          tabIndex={0}
          // contain: a wide table or code line scrolls here instead of widening the form around it.
          className="min-h-[110px] overflow-x-auto rounded-lg border border-line px-3 py-2 [contain:inline-size]"
        >
          {value.trim() ? (
            <Suspense fallback={<p className="text-[13px] text-muted">Loading the preview…</p>}>
              <Markdown text={value} file={files?.show} />
            </Suspense>
          ) : (
            <p className="text-[13px] text-muted">Nothing to preview.</p>
          )}
        </div>
      )}
    </div>
  );
}
