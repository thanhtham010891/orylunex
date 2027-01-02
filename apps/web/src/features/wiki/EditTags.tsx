import { useState } from "react";
import { versionConflict } from "../../shared/api/http";
import { parseTags } from "../../shared/lib/format";
import { ConfirmDialog } from "../../shared/ui/ConfirmDialog";
import { useActionToast } from "../../shared/ui/Toast";
import { TagsField } from "../tasks";
import { useEditPage } from "./api";
import { tagsError } from "./tags";
import type { WikiPage } from "./types";

/** Changes the tags of a page, in a dialog that stays when they are refused. */
export function EditTags({ page, onClose }: { page: WikiPage; onClose: () => void }) {
  const edit = useEditPage(page.id);
  const { toast, fail } = useActionToast();
  const [text, setText] = useState(page.tags.join(", "));
  const [error, setError] = useState("");
  // What the person saw: tags somebody else saved meanwhile are not replaced without a word.
  const [base, setBase] = useState(page);
  const tags = parseTags(text);
  async function save() {
    const wrong = tagsError(tags);
    setError(wrong);
    if (wrong) return;
    try {
      await edit.mutateAsync({ version: base.version, tags }).catch((err: unknown) => {
        // Something else of the page changed: saved once more, on the version it has now.
        const current = versionConflict<WikiPage>(err);
        if (current?.tags.join() !== base.tags.join()) throw err;
        return edit.mutateAsync({ version: current.version, tags });
      });
    } catch (err) {
      const current = versionConflict<WikiPage>(err);
      if (!current) return fail(err);
      setBase(current);
      setError(`Somebody else changed them to “${current.tags.join(", ")}”. Save to replace those with yours.`);
      return;
    }
    toast("Tags saved");
    onClose();
  }
  return (
    <ConfirmDialog
      open
      danger={false}
      title="Edit tags"
      message=""
      confirmText="Save"
      busy={edit.isPending}
      onCancel={onClose}
      onConfirm={() => void save()}
    >
      <form
        className="mb-5 grid gap-2"
        onSubmit={(event) => {
          event.preventDefault();
          void save();
        }}
      >
        <TagsField text={text} tags={tags} error={error} onChange={setText} />
      </form>
    </ConfirmDialog>
  );
}
