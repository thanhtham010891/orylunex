import { useEffect } from "react";
import { isListKey, rowLinks } from "../list/useListKeys";

/** On the board, h and l: the card at the same height in the column before or after, or its last card. */
function nextColumn(from: HTMLElement | undefined, by: number): HTMLElement | undefined {
  const columns = [...document.querySelectorAll<HTMLElement>("[data-list-keys] section")];
  if (!columns.length) return undefined; // the list has no columns
  const column = from?.closest("section");
  if (!from || !column || !columns.includes(column)) return rowLinks()[0];
  const row = rowLinks(column).indexOf(from);
  for (let i = columns.indexOf(column) + by; i >= 0 && i < columns.length; i += by) {
    const links = rowLinks(columns[i]);
    if (links.length) return links[Math.min(row, links.length - 1)];
  }
  return undefined;
}

/** The keys h and l of the board; the others are those of the list too (useListKeys). */
export function useColumnKeys() {
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if ((event.key !== "h" && event.key !== "l") || !isListKey(event)) return;
      const from = rowLinks().find((link) => link.closest("li")?.contains(document.activeElement));
      const target = nextColumn(from, event.key === "l" ? 1 : -1);
      if (!target) return;
      event.preventDefault();
      target.focus();
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, []);
}
