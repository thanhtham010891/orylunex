import { type DragEvent, useEffect, useState } from "react";
import { fits, type Tree } from "./tree";
import type { Place } from "./types";

/** Where a dragged page would go: right before or after a page, or inside it. */
export interface Spot {
  id: number;
  how: "before" | "after" | "in";
}

/** The share of a row at its top and its bottom that means before and after it; the middle means inside. */
const EDGE = 0.28;
/** A closed folder opens once a page is held over it for this long. */
const OPENS_AFTER_MS = 600;

/** Dragging the pages of a tree with the mouse; the menu of each row does the same without one. */
export function useTreeDrag({
  tree,
  isOpen,
  open,
  onMove,
}: {
  tree: Tree;
  isOpen: (id: number) => boolean;
  open: (id: number) => void;
  onMove: (id: number, place: Place) => void;
}) {
  const [moving, setMoving] = useState<number | null>(null);
  const [spot, setSpot] = useState<Spot | null>(null);

  const into = spot?.how === "in" && !isOpen(spot.id) ? spot.id : null;
  useEffect(() => {
    if (into === null) return;
    const timer = setTimeout(() => open(into), OPENS_AFTER_MS);
    return () => clearTimeout(timer);
  }, [into, open]);

  const parentOf = ({ id, how }: Spot) => (how === "in" ? id : (tree.page(id)?.parent_id ?? null));

  function spotAt(event: DragEvent, id: number): Spot | null {
    if (moving === null) return null;
    const row = event.currentTarget.getBoundingClientRect();
    const y = (event.clientY - row.top) / row.height;
    let how: Spot["how"] = y < EDGE ? "before" : y > 1 - EDGE ? "after" : "in";
    // Right below the row of an open folder stand its own pages.
    if (how === "after" && tree.below(id).length && isOpen(id)) how = "in";
    return id !== moving && fits(tree, moving, parentOf({ id, how })) ? { id, how } : null;
  }

  const end = () => {
    setMoving(null);
    setSpot(null);
  };

  return {
    moving,
    spot,
    /** For what is around the rows: out of it, nothing is marked. */
    onLeave: (event: DragEvent) => {
      if (!event.currentTarget.contains(event.relatedTarget as Node | null)) setSpot(null);
    },
    row: (id: number, title: string) => ({
      draggable: true,
      onDragStart: (event: DragEvent) => {
        event.dataTransfer.effectAllowed = "move";
        event.dataTransfer.setData("text/plain", title);
        setMoving(id);
      },
      onDragOver: (event: DragEvent) => {
        const at = spotAt(event, id);
        if (at) event.preventDefault();
        if (at?.id !== spot?.id || at?.how !== spot?.how) setSpot(at);
      },
      onDrop: (event: DragEvent) => {
        const at = spotAt(event, id);
        if (at && moving !== null) {
          event.preventDefault();
          onMove(moving, { parent_id: parentOf(at), ...(at.how === "in" ? {} : { [at.how]: at.id }) });
        }
        end();
      },
      onDragEnd: end,
    }),
  };
}
