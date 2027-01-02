import { useState } from "react";
import { plural } from "../../shared/lib/format";
import { ConfirmDialog } from "../../shared/ui/ConfirmDialog";
import { PlacePicker } from "./PlacePicker";
import { branchOf, type Tree } from "./tree";

/** Asks below which page another one goes. */
export function MovePage({
  tree,
  id,
  onMove,
  onClose,
}: {
  tree: Tree;
  id: number;
  onMove: (parent: number | null) => void;
  onClose: () => void;
}) {
  const page = tree.page(id);
  const now = page?.parent_id ?? null;
  const [parent, setParent] = useState(now);
  const inside = branchOf(tree, id).length - 1;
  return (
    <ConfirmDialog
      open
      danger={false}
      title="Move to…"
      message={`“${page?.title ?? ""}”${inside ? ` and the ${plural(inside, "page")} inside go` : " goes"} to the end of the place you choose.`}
      confirmText="Move"
      onCancel={onClose}
      onConfirm={() => {
        if (parent !== now) onMove(parent);
        onClose();
      }}
    >
      <div className="mb-5">
        <PlacePicker tree={tree} value={parent} moving={id} onChange={setParent} />
      </div>
    </ConfirmDialog>
  );
}
