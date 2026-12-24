/** What a format button of the markdown editor does. */
export type Format = "bold" | "italic" | "code" | "link" | "bullets" | "numbers" | "tasks";

/** One change to a text: `insert` replaces `from`–`to`, then `select` is the selection in the new text. */
export interface Edit {
  from: number;
  to: number;
  insert: string;
  select: [number, number];
}

const MARK: Record<"bold" | "italic" | "code", string> = { bold: "**", italic: "_", code: "`" };
const PLACEHOLDER: Record<"bold" | "italic" | "code", string> = {
  bold: "bold text",
  italic: "italic text",
  code: "code",
};

/** Marks around the selection, or taken off when they are there already; a placeholder, selected, when none is. */
function wrap(text: string, start: number, end: number, format: "bold" | "italic" | "code"): Edit {
  const mark = MARK[format];
  const n = mark.length;
  if (start >= n && text.slice(start - n, start) === mark && text.slice(end, end + n) === mark) {
    const inner = text.slice(start, end);
    return { from: start - n, to: end + n, insert: inner, select: [start - n, end - n] };
  }
  // A code selection over several lines becomes a block.
  if (format === "code" && text.slice(start, end).includes("\n")) {
    const lead = start === 0 || text[start - 1] === "\n" ? "" : "\n";
    const inner = text.slice(start, end).replace(/\n$/, "");
    const insert = `${lead}\`\`\`\n${inner}\n\`\`\`\n`;
    const open = start + lead.length + 4;
    return { from: start, to: end, insert, select: [open, open + inner.length] };
  }
  const inner = start === end ? PLACEHOLDER[format] : text.slice(start, end);
  return { from: start, to: end, insert: `${mark}${inner}${mark}`, select: [start + n, start + n + inner.length] };
}

/** `[selection](https://)`, with the address selected to be typed; without a selection, the words are selected. */
function link(text: string, start: number, end: number): Edit {
  const words = text.slice(start, end);
  if (!words) {
    const insert = "[link text](https://)";
    return { from: start, to: end, insert, select: [start + 1, start + 10] };
  }
  const insert = `[${words}](https://)`;
  const url = start + words.length + 3;
  return { from: start, to: end, insert, select: [url, url + 8] };
}

const PREFIX: Record<"bullets" | "numbers" | "tasks", RegExp> = {
  bullets: /^- (?!\[[ xX]\] )/,
  numbers: /^\d+\. /,
  tasks: /^- \[[ xX]\] /,
};

/**
 * The lines touched by the selection become a list, or stop being one when each already is that list. A line that is
 * another list changes to this one.
 */
function list(text: string, start: number, end: number, format: "bullets" | "numbers" | "tasks"): Edit {
  // From 0, lastIndexOf would look at the first character: a text that starts with a new line.
  const from = start === 0 ? 0 : text.lastIndexOf("\n", start - 1) + 1;
  // A selection ending at the start of a line does not touch that line.
  const last = end > start && text[end - 1] === "\n" ? end - 1 : end;
  const lineEnd = text.indexOf("\n", last);
  const to = lineEnd === -1 ? text.length : lineEnd;
  const lines = text.slice(from, to).split("\n");
  const own = PREFIX[format];
  const any = /^(- \[[ xX]\] |- \\(?=\[[ xX]\] )|- |\d+\. )/;
  const off = lines.every((line) => own.test(line));
  let n = 0;
  const insert = lines
    .map((line) => {
      if (off) return line.replace(any, "");
      const bare = line.replace(any, "");
      n += 1;
      // A bullet whose text starts with a box would be a task: the backslash keeps the box as text.
      const bullet = /^\[[ xX]\] /.test(bare) ? "- \\" : "- ";
      return `${format === "bullets" ? bullet : format === "tasks" ? "- [ ] " : `${n}. `}${bare}`;
    })
    .join("\n");
  // One empty line: the caret goes after the marker, ready to type.
  const select: [number, number] =
    lines.length === 1 && !lines[0] ? [from + insert.length, from + insert.length] : [from, from + insert.length];
  return { from, to, insert, select };
}

/** The change a format button makes to `text`, whose selection is `start`–`end`. */
export function formatText(text: string, start: number, end: number, format: Format): Edit {
  if (format === "link") return link(text, start, end);
  if (format === "bullets" || format === "numbers" || format === "tasks") return list(text, start, end, format);
  return wrap(text, start, end, format);
}

/** The text after an edit. */
export function applyEdit(text: string, edit: Edit): string {
  return text.slice(0, edit.from) + edit.insert + text.slice(edit.to);
}
