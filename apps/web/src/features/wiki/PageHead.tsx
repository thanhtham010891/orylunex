import { type MouseEvent, type ReactNode, useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { LIMITS } from "../../shared/api/limits";
import { focusIfLost } from "../../shared/lib/focus";
import { formatDateTime } from "../../shared/lib/format";
import { formatWhen } from "../../shared/lib/when";
import { wikiHref } from "../../shared/lib/wikiHref";
import { Icon } from "../../shared/ui/Icon";
import { InlineText } from "../../shared/ui/InlineText";
import { MENU_ITEM, MoreMenu } from "../../shared/ui/MoreMenu";
import { useActionToast } from "../../shared/ui/Toast";
import { useInlineEdit } from "../../shared/ui/useInlineEdit";
import { TagChip, TaskId } from "../tasks";
import { useConfirmPage, useEditPage } from "./api";
import { EditTags } from "./EditTags";
import type { Tree } from "./tree";
import { TrashPageDialog } from "./TrashPageDialog";
import type { WikiPage } from "./types";

/** Who stands behind what the page says, or wrote it, and when. */
function standing(page: WikiPage): [did: string, by: string, at: string] {
  if (page.confirmed_by && page.confirmed_at) return ["Confirmed by", page.confirmed_by.name, page.confirmed_at];
  const did = page.edited_at !== page.created_at ? "Edited by" : page.text ? "Written by" : "Made by";
  return [did, page.edited_by.name, page.edited_at];
}

/** The top of a page: its number and title, who stands behind it, its tags, and what is done to it as a whole. `notice`: a
 * line below. */
export function PageHead({
  page,
  project,
  tree,
  notice,
}: {
  page: WikiPage;
  project: number;
  tree: Tree;
  notice: ReactNode;
}) {
  const edit = useEditPage(page.id);
  const confirm = useConfirmPage(page.id);
  const { toast, fail } = useActionToast();
  const navigate = useNavigate();
  const title = useInlineEdit();
  const [dialog, setDialog] = useState<"tags" | "trash" | null>(null);
  const [did, by, at] = standing(page);

  const undo = { label: "Undo", onClick: () => void confirm.mutateAsync(null).catch(fail) };
  const confirmIt = () => {
    confirming.current = true;
    confirm.mutate(page.version, { onError: fail, onSuccess: () => toast("Confirmed", { action: undo }) });
  };
  // Its button is gone then: the focus goes on from what it changed.
  const standingLine = useRef<HTMLSpanElement>(null);
  const confirming = useRef(false);
  useEffect(() => {
    if (page.agreed && confirming.current) focusIfLost(standingLine.current);
    confirming.current = false;
  }, [page.agreed]);
  /** Closes the menu, whose button gets the focus back from the dialog. */
  const ask = (what: "tags" | "trash") => (event: MouseEvent) => {
    const menu = event.currentTarget.closest("details");
    menu?.querySelector("summary")?.focus();
    menu?.removeAttribute("open");
    setDialog(what);
  };

  return (
    <div className="mb-6 flex items-start justify-between gap-4">
      <div className="min-w-0 flex-1">
        {title.editing ? (
          <InlineText
            saved={page}
            what="page"
            name="Title"
            textOf={(saved) => saved.title}
            save={(version, text) => edit.mutateAsync({ version, title: text })}
            saving={edit.isPending}
            max={LIMITS.title}
            line
            onClose={title.close}
          />
        ) : (
          <div className="group flex items-start gap-1.5">
            <TaskId id={page.id} className="text-[22px] leading-tight" />
            <h1 className="min-w-0 text-[22px] leading-tight font-semibold tracking-tight break-words">{page.title}</h1>
            <button
              ref={title.button}
              type="button"
              className="btn btn-ghost btn-icon size-7 shrink-0 opacity-60 group-hover:opacity-100 focus-visible:opacity-100"
              aria-label="Edit title"
              title="Edit title"
              onClick={title.open}
            >
              <Icon name="edit" className="size-3.5" />
            </button>
          </div>
        )}
        <div className="mt-2 flex flex-wrap items-center gap-1.5 text-[13px] text-muted">
          <span ref={standingLine} tabIndex={-1} className="outline-none">
            {did} {by},{" "}
            <time dateTime={at} title={formatDateTime(at)}>
              {formatWhen(at)}
            </time>
          </span>
          {!page.agreed && page.text && (
            <button
              type="button"
              className="btn btn-sm"
              title="Say that you stand behind this text"
              disabled={confirm.isPending}
              onClick={confirmIt}
            >
              Confirm
            </button>
          )}
          {page.tags.map((tag) => (
            <TagChip key={tag} tag={tag} />
          ))}
        </div>
        {notice}
      </div>
      {!title.editing && (
        <MoreMenu>
          <button type="button" className={MENU_ITEM} onClick={ask("tags")}>
            <Icon name="edit" className="size-4 text-muted" />
            Edit tags
          </button>
          <button type="button" className={`${MENU_ITEM} text-danger`} onClick={ask("trash")}>
            <Icon name="trash" className="size-4" />
            Delete
          </button>
        </MoreMenu>
      )}
      {dialog === "tags" && <EditTags page={page} onClose={() => setDialog(null)} />}
      {dialog === "trash" && (
        <TrashPageDialog
          page={page}
          tree={tree}
          onClose={() => setDialog(null)}
          onTrashed={() => void navigate(wikiHref(project, page.parent_id ?? undefined))}
        />
      )}
    </div>
  );
}
