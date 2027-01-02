import { useActionToast } from "../../shared/ui/Toast";
import { useMovePage } from "./api";
import { placeOf, TOP, type Tree } from "./tree";
import type { Place } from "./types";

/** Moves pages of a tree, and says so with an Undo; `quiet`: a step up or down, which is seen. */
export function useMoving(tree: Tree) {
  const { mutateAsync, isPending } = useMovePage();
  const { toast, fail } = useActionToast();
  function move(id: number, place: Place, quiet = false) {
    const before = placeOf(tree, id);
    const parent = place.parent_id ?? null;
    const said =
      parent === before.parent_id
        ? "Order changed"
        : `Moved to “${parent === null ? TOP : (tree.page(parent)?.title ?? "")}”`;
    const action = { label: "Undo", onClick: () => void mutateAsync({ id, place: before }).catch(fail) };
    // Not the callbacks of `mutate`: they are dropped once another move begins, or the wiki is left.
    mutateAsync({ id, place }).then(() => quiet || toast(said, { action }), fail);
  }
  return { move, busy: isPending };
}
