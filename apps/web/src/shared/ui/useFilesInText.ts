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

  /** Names files at the caret, through the browser's undo where it can. After an upload the text may have changed, and
   * the user may be elsewhere: it is read from the textarea, and the focus is taken only from inside this field. */
  function name(named: NamedFile[]) {
    const el = area.current;
    if (!el || !named.length) return;
    // After a selection, not in its place.
    const from = el.selectionEnd;
    const gap = from > 0 && !/\s/.test(el.value[from - 1] ?? "") ? " " : "";
    const insert = `${gap}${named.map(fileLink).join(" ")} `;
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

  const upload = (chosen: File[]) => void files?.add(chosen).then(name);
  const dragsFiles = (e: DragEvent) => Boolean(files) && !disabled && e.dataTransfer.types.includes("Files");

  return {
    root,
    dragging,
    name,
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
