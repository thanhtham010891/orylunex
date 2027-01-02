import { type ClipboardEvent, type DragEvent, type RefObject, useRef, useState } from "react";
import { fileLink, type NamedFile, type TextFiles } from "../lib/fileLinks";
import { applyEdit } from "../lib/markdownFormat";

/**
 * Files in the text of a MarkdownField: names one at the caret, and uploads then names those chosen, dropped on the
 * field (`root`) or pasted. `select`: the selection to restore once a text set without the browser's undo is rendered.
 */
export function useFilesInText({
  area,
  files,
  disabled,
  onChange,
  select,
}: {
  area: RefObject<HTMLTextAreaElement | null>;
  files?: TextFiles;
  disabled?: boolean;
  onChange: (value: string) => void;
  select: RefObject<[number, number] | null>;
}) {
  const root = useRef<HTMLDivElement>(null);
  const [dragging, setDragging] = useState(false);

  /** Inserts at the caret, through the browser's undo where it can. Meanwhile the text may have changed, and the user
   * may be elsewhere: it is read from the textarea, and the focus is taken only from inside this field. `made`: what to
   * insert, by the text before the caret and after it. `lineEnd`: at the end of the caret's line instead. */
  function insertAtCaret(made: (before: string, after: string) => string, lineEnd = false) {
    const el = area.current;
    if (!el) return;
    // After a selection, not in its place.
    const caret = el.selectionEnd;
    const end = el.value.indexOf("\n", caret);
    const from = !lineEnd ? caret : end < 0 ? el.value.length : end;
    const insert = made(el.value.slice(0, from), el.value.slice(from));
    const here = !el.closest("[hidden]") && root.current?.contains(document.activeElement);
    if (here) {
      el.focus();
      el.setSelectionRange(from, from);
    }
    const typed =
      here && typeof document.execCommand === "function" && document.execCommand("insertText", false, insert);
    if (typed) return;
    const caretAt = from + insert.length;
    if (here) select.current = [caretAt, caretAt];
    onChange(applyEdit(el.value, { from, to: from, insert, select: [caretAt, caretAt] }));
  }

  function name(named: NamedFile[]) {
    if (named.length) insertAtCaret((before) => `${/\S$/.test(before) ? " " : ""}${named.map(fileLink).join(" ")} `);
  }

  /** As a paragraph of its own, apart from what is written before and after: it cuts no line in two. */
  const write = (paragraph: string) =>
    insertAtCaret((before, after) => {
      const gap = !before.trim() || /\n\s*\n\s*$/.test(before) ? "" : "\n\n";
      const rest = !after.trim() || /^\s*\n\s*\n/.test(after) ? "" : "\n\n";
      return `${gap}${paragraph}${rest}`;
    }, true);

  const upload = (chosen: File[]) => void files?.add(chosen).then(name);
  const dragsFiles = (e: DragEvent) => Boolean(files) && !disabled && e.dataTransfer.types.includes("Files");

  return {
    root,
    dragging,
    name,
    write,
    upload,
    onDragOver: (e: DragEvent) => {
      if (!dragsFiles(e)) return;
      e.preventDefault();
      setDragging(true);
    },
    onDragLeave: () => setDragging(false),
    onDrop: (e: DragEvent) => {
      setDragging(false);
      if (!dragsFiles(e)) return;
      e.preventDefault();
      upload([...e.dataTransfer.files]);
    },
    onPaste: (e: ClipboardEvent) => {
      const pasted = [...e.clipboardData.files];
      // Text copied from a document comes with a picture of itself: the text is what is wanted.
      if (!files || !pasted.length || e.clipboardData.types.includes("text/plain")) return;
      e.preventDefault();
      upload(pasted);
    },
  };
}
