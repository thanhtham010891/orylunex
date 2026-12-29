/** A node of the markdown tree, as far as this needs it. */
interface Node {
  type: string;
  value?: string;
  url?: string;
  title?: string | null;
  lang?: string | null;
  meta?: string | null;
  ordered?: boolean | null;
  children?: Node[];
  position?: { start: { offset?: number }; end: { offset?: number } };
}

/** What is written with characters that show as nothing, and may keep them: emojis, and two letters joined or kept apart
 * in the scripts that need it. Some letters and marks show as nothing themselves (\p{DI}): not those. */
const KEPT = [
  /\p{Extended_Pictographic}\p{Emoji_Modifier}?[\uFE0E\uFE0F]?(?:\u200D\p{Extended_Pictographic}\p{Emoji_Modifier}?\uFE0F?)*/u,
  /[#*\d]\uFE0F\u20E3/u,
  /(?!\p{Script=Latin}|\p{DI})\p{L}(?:(?!\p{DI})\p{M})*[\u200C\u200D](?=(?!\p{DI})[\p{L}\p{M}])/u,
];
/** Any other such character, a space of another width included: a text may hide words in them, or turn the text around
 * them. */
const NOTHING = /(?![\t\n\r \u00A0\u202F\u3000])[\p{Default_Ignorable_Code_Point}\p{Cf}\p{Co}\p{Cc}\p{Z}\u2800]/u;
// Marked as pure: otherwise the bundler puts this file into the first visit, where nothing uses it.
const UNSEEN = /* @__PURE__ */ (() => new RegExp(`(${KEPT.map((r) => r.source).join("|")})|${NOTHING.source}`, "gu"))();

export const codeOf = (c: string) => `⟨U+${(c.codePointAt(0) ?? 0).toString(16).toUpperCase().padStart(4, "0")}⟩`;

/** `text` with each character nobody would see named by its code. */
export const visible = (text: string) => text.replace(UNSEEN, (c, kept?: string) => kept ?? codeOf(c));

/** What holds blocks, not words. */
const HOLDS_BLOCKS = new Set(["root", "blockquote", "listItem", "footnoteDefinition"]);
/** What shows only in part, or not at all: shown as it was written. */
const AS_WRITTEN = new Set([
  "html",
  "definition",
  "footnoteDefinition",
  "footnoteReference",
  "image",
  "imageReference",
  "linkReference",
]);

const plain = (node: Node): string => node.value ?? (node.children ?? []).map(plain).join("");
/** Whether the text of a link is its address already. */
const saysItsAddress = (link: Node) => {
  const text = plain(link);
  return [text, `http://${text}`, `mailto:${text}`].includes(link.url ?? "");
};
/** Of more, the last ones are out of sight on a phone. */
const MOST_COLUMNS = 8;
/** Cells past the last column of the header are left out of a table. */
const losesCells = ({ children: rows = [] }: Node) =>
  rows.some((row) => (row.children?.length ?? 0) > Math.min(rows[0]?.children?.length ?? 0, MOST_COLUMNS));

/** Whether a list would show other numbers than those written: only the first counts, and a long one is cut off at the
 * edge. A list written "1. 1. 1." counts on, as its writer means it to. */
const losesNumbers = ({ ordered, children: items = [] }: Node, source: (node: Node) => string) => {
  if (!ordered) return false;
  const numbers = items.map((item) => /^\d+/.exec(source(item))?.[0] ?? "");
  const first = Number(numbers[0]);
  return !numbers.every((n) => n === "1") && numbers.some((n, i) => n.length > 2 || Number(n) !== first + i);
};

/**
 * For a text somebody agrees to or puts back, a plugin of the markdown: nothing written in it goes unseen. HTML, comments, images and
 * references show as they were written, and a link is followed by its address.
 */
export function allShown() {
  return (tree: Node, file: unknown) => {
    const written = String(file);
    const source = ({ position, value = "" }: Node) =>
      position ? written.slice(position.start.offset, position.end.offset) : value;

    const shown = (node: Node, parent: Node): Node[] => {
      const loses =
        AS_WRITTEN.has(node.type) ||
        // In a quote or a list there may be no room for its columns.
        (node.type === "table" && (parent.type !== "root" || losesCells(node))) ||
        (node.type === "list" && losesNumbers(node, source));
      if (loses) return [{ type: HOLDS_BLOCKS.has(parent.type) ? "code" : "text", value: visible(source(node)) }];
      if (node.value !== undefined) node.value = visible(node.value);
      if (node.type === "code" && node.lang)
        node.value = `\`\`\`${visible([node.lang, node.meta].filter(Boolean).join(" "))}\n${node.value}\n\`\`\``;
      const bare = node.type === "link" && !node.title && saysItsAddress(node);
      node.children = node.children?.flatMap((child) => shown(child, node));
      if (node.type !== "link" || bare) return [node];
      const title = node.title ? ` "${node.title}"` : "";
      return [node, { type: "text", value: visible(` (${node.url}${title})`) }];
    };
    tree.children = tree.children?.flatMap((child) => shown(child, tree));
  };
}
