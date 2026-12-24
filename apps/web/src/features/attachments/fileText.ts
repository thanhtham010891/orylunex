/** What of a text file is shown: a longer one would freeze the tab. */
export const SHOWN_CHARS = 200_000;
/** Of markdown: some texts take a time that grows with the square of their length. */
export const SHOWN_MARKDOWN = 100_000;
export const SHOWN_ROWS = 1000;
export const SHOWN_COLUMNS = 50;

/** The start of a long text, up to the end of a line where one ends near; a shorter text as it is. */
export function startOf(text: string, max = SHOWN_CHARS): string {
  if (text.length <= max) return text;
  const start = text.slice(0, max);
  const line = start.lastIndexOf("\n");
  return line > max / 2 ? start.slice(0, line) : start.replace(/[\uD800-\uDBFF]$/, "");
}

/** Deeper levels are not indented further: the spaces alone would fill the page. */
const MAX_INDENT = 40;

/**
 * JSON with a line per value, indented. Only the space between its parts changes: reading it into values and writing
 * these would change long numbers and drop repeated keys. It may be cut anywhere.
 */
export function indentJson(text: string): string {
  let out = "";
  let depth = 0;
  const line = () => "\n" + "  ".repeat(Math.min(depth, MAX_INDENT));
  // A string (unclosed where the text was cut), an empty list or object, a mark, or a run of anything else.
  for (const [part] of text.matchAll(/"(?:[^"\\]|\\.)*(?:"|\\?$)|\[\s*\]|\{\s*\}|[[\]{},:]|[^\s"[\]{},:]+/g)) {
    if (part === "[" || part === "{") {
      depth += 1;
      out += part + line();
    } else if (part === "]" || part === "}") {
      depth -= 1;
      out += line() + part;
    } else if (part === ",") out += part + line();
    else if (part === ":") out += ": ";
    else out += /^[[{]/.test(part) ? part.replace(/\s+/g, "") : part;
  }
  return out;
}

/** What separates the values: the most used of comma, semicolon (Excel in many countries) and tab in the first line
 * that is not empty, outside its quoted values. */
function separatorOf(text: string): string {
  const bare = text.replace(/(?<![^,;\t\r\n])"(?:[^"]|"")*"?/g, "");
  const first = /[^\r\n]+/.exec(bare)?.[0] ?? "";
  const uses = (mark: string) => first.split(mark).length;
  return [",", ";", "\t"].reduce((best, mark) => (uses(mark) > uses(best) ? mark : best));
}

/** The rows of a CSV text, `max` at most: quoted values may hold separators, line breaks and doubled quotes. */
export function csvRows(text: string, max = SHOWN_ROWS): string[][] {
  const separator = separatorOf(text);
  const rows: string[][] = [];
  let row: string[] = [];
  let value = "";
  let quoted = false;
  const endRow = () => {
    row.push(value);
    // An empty line is no row.
    if (row.length > 1 || value) rows.push(row);
    row = [];
    value = "";
  };
  for (let i = 0; i < text.length && rows.length < max; i++) {
    const char = text[i] ?? "";
    if (quoted) {
      if (char !== '"') value += char;
      else if (text[i + 1] === '"') {
        value += char;
        i += 1;
      } else quoted = false;
    } else if (char === '"' && !value) quoted = true;
    else if (char === separator) {
      row.push(value);
      value = "";
    } else if (char === "\n") endRow();
    else if (char !== "\r" || text[i + 1] !== "\n") value += char;
  }
  if (rows.length < max) endRow();
  return rows;
}
