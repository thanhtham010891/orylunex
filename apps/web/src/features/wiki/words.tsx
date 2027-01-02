import type { ReactNode } from "react";

/** A line of markdown as plain words: a list is no place for links and code. */
export const plainLine = (line: string) =>
  line
    .replace(/!?\[([^\]]*)\]\([^)]*\)/g, "$1")
    .replace(/[*`]/g, "")
    .replace(/[\s|]+/g, " ")
    .trim();

const lower = (text: string) => text.toLowerCase().normalize("NFC");
const plain = (text: string) =>
  lower(text)
    .normalize("NFD")
    .replace(/[\u0300-\u036f]/g, "")
    .replaceAll("đ", "d");

/** How texts are compared with the words looked for, by the rule of the server (core/text.py): words typed without
 * accents are found with any, those with accents only as they are written. */
const foldFor = (words: string) => (plain(words) === lower(words) ? plain : lower);

export const holds = (text: string, words: string) => foldFor(words)(text).includes(foldFor(words)(words.trim()));

/** `text` with the words looked for marked. */
export function Marked({ text, words }: { text: string; words: string }) {
  const fold = foldFor(words);
  const wanted = fold(words.trim());
  const letters = [...text.normalize("NFC")];
  // Which letter each character of the folded text comes from: folding makes a few longer.
  const from: number[] = [];
  let folded = "";
  letters.forEach((letter, i) => {
    const made = fold(letter);
    folded += made;
    for (let n = 0; n < made.length; n++) from.push(i);
  });
  const parts: ReactNode[] = [];
  let done = 0;
  for (let at = wanted ? folded.indexOf(wanted) : -1; at >= 0; at = folded.indexOf(wanted, at + wanted.length)) {
    const start = from[at] ?? 0;
    const end = (from[at + wanted.length - 1] ?? start) + 1;
    parts.push(
      letters.slice(done, start).join(""),
      <mark key={at} className="rounded-sm bg-warning-soft text-warning">
        {letters.slice(start, end).join("")}
      </mark>,
    );
    done = end;
  }
  return (
    <>
      {parts}
      {letters.slice(done).join("")}
    </>
  );
}
