/* Whether something of the page is being dragged: loading the page again would take the card from under the pointer. */

let dragging = false;

export const isDragging = () => dragging;

/** Follows every drag of the page; returns what stops it. */
export function listenToDrags(): () => void {
  const start = () => {
    dragging = true;
  };
  const end = () => {
    dragging = false;
  };
  // A card redrawn elsewhere by its drop gets no `dragend`; a new press means that any drag is over.
  const ends = ["dragend", "drop", "pointerdown"];
  document.addEventListener("dragstart", start, true);
  for (const type of ends) document.addEventListener(type, end, true);
  return () => {
    end();
    document.removeEventListener("dragstart", start, true);
    for (const type of ends) document.removeEventListener(type, end, true);
  };
}
