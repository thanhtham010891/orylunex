// Only the task page ticks steps: kept out of format.ts, which the first visit loads.

/**
 * The description with the task-list item whose marker starts at `offset` ticked or unticked, or null when there is
 * no such item there or it is already in that state (the text changed meanwhile).
 */
export function toggleTaskAt(markdown: string, offset: number, checked: boolean): string | null {
  const item = /(?:[-*+]|\d{1,9}[.)])[ \t]+\[([ xX])\]/y;
  item.lastIndex = offset;
  const found = item.exec(markdown);
  if (!found || (found[1] !== " ") === checked) return null;
  const box = offset + found[0].length - 2;
  return markdown.slice(0, box) + (checked ? "x" : " ") + markdown.slice(box + 1);
}
