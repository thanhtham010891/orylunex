/** As long as a line of a list still reads at a glance. */
const LONGEST = 110;
/** What makes a line more than words: a list, a quote, a fence; a link, a mention, a mark that is not taken off below. */
const NOT_WORDS = /^(?:[-+*>]|\d+[.)])\s|^(?:`{3}|~{3}|\|)|[[\]<>*_~\\|`]|[#@]\d|https?:/;

/**
 * The first line of a text in markdown as its title, when it can stand as one: short, and plain words once the marks
 * of a heading, of bold and of code are off. `rest` is what comes after it. Null when it cannot: nothing is left out or
 * cut, so the whole text is shown then.
 */
export function headline(text: string): { title: string; rest: string } | null {
  const [first = "", ...lines] = text.trim().split("\n");
  const heading = /^#{1,6}\s+/;
  const title = first
    .trim()
    .replace(heading, "")
    .replace(/\*\*([^*]+)\*\*/g, "$1")
    .replace(/`([^`]+)`/g, "$1")
    .trim();
  // A line that goes on in the next one is no title, but for a heading and a question.
  const ends = !lines.length || !lines[0]?.trim() || heading.test(first) || title.endsWith("?");
  if (!title || title.length > LONGEST || !ends || NOT_WORDS.test(title)) return null;
  return {
    title,
    rest: lines
      .join("\n")
      .replace(/^(?:[^\S\n]*\n)+/, "")
      .trimEnd(),
  };
}
