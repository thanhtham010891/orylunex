import { plural } from "../../shared/lib/format";
import { ConfirmDialog } from "../../shared/ui/ConfirmDialog";
import { useActionToast } from "../../shared/ui/Toast";
import { useRestorePage, useTrashPage } from "./api";
import { branchOf, type Tree } from "./tree";
import type { WikiPage } from "./types";

/** Confirms, then moves a page and all inside it to the trash, with an Undo. */
export function TrashPageDialog({
  page,
  tree,
  onClose,
  onTrashed,
}: {
  page: WikiPage;
  tree: Tree;
  onClose: () => void;
  onTrashed: () => void;
}) {
  const restore = useRestorePage();
  const { toast, fail } = useActionToast();
  const inside = branchOf(tree, page.id).length - 1;
  const trash = useTrashPage(page, () => {
    const undo = { label: "Undo", onClick: () => void restore.mutateAsync({ id: page.id }).catch(fail) };
    toast(`${inside ? plural(inside + 1, "page") : "Page"} moved to the trash`, { action: undo });
    onTrashed();
  });
  return (
    <ConfirmDialog
      open
      title="Move to trash?"
      message={`“${page.title}”${inside ? ` and the ${plural(inside, "page")} inside move` : " moves"} to the trash. You can restore ${inside ? "them" : "it"} from there.`}
      confirmText={inside ? `Move ${inside + 1} pages to trash` : "Move to trash"}
      busy={trash.isPending}
      onCancel={onClose}
      onConfirm={() => trash.mutate(page.version, { onError: fail, onSettled: onClose })}
    />
  );
}
