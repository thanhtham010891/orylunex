import { type KeyboardEvent, useState } from "react";
import { Link } from "react-router";
import { wikiHref } from "../../shared/lib/wikiHref";
import { Icon } from "../../shared/ui/Icon";
import { RowMenu } from "./RowMenu";
import { fits, stepped, type Tree } from "./tree";
import type { PageTitle, Place } from "./types";
import { useTreeDrag } from "./useTreeDrag";

interface Props {
  project: number;
  tree: Tree;
  /** The page shown beside it. */
  current?: number;
  isOpen: (id: number) => boolean;
  setOpen: (id: number, open: boolean) => void;
  onMove: (id: number, place: Place, quiet?: boolean) => void;
  /** A move is under way: the next step waits until the tree is as it left it. */
  busy: boolean;
  onNewInside: (id: number) => void;
  /** Asks where a page goes. */
  onChoosePlace: (id: number) => void;
}

const MARKS = {
  before: "before:absolute before:inset-x-1 before:-top-px before:h-0.5 before:rounded before:bg-primary",
  after: "after:absolute after:inset-x-1 after:-bottom-px after:h-0.5 after:rounded after:bg-primary",
  in: "bg-primary-soft ring-1 ring-primary ring-inset",
};

/**
 * The pages of a wiki, each folder with what is in it. A page is dragged between two others, or onto one to go inside;
 * its menu does the same with the keyboard. The up and down arrows go from page to page, right and left open and close.
 */
export function PageTree({ project, tree, current, isOpen, setOpen, onMove, busy, onNewInside, onChoosePlace }: Props) {
  const drag = useTreeDrag({ tree, isOpen, open: (id) => setOpen(id, true), onMove });
  const [menu, setMenu] = useState<{ id: number; button: HTMLElement } | null>(null);
  const asked = menu && tree.page(menu.id);

  function onKeyDown(event: KeyboardEvent<HTMLAnchorElement>, id: number) {
    const step = { ArrowDown: 1, ArrowUp: -1 }[event.key];
    if (step) {
      event.preventDefault();
      const links = [...(event.currentTarget.closest("[data-tree]")?.querySelectorAll("a") ?? [])];
      links[links.indexOf(event.currentTarget) + step]?.focus();
    } else if (event.key === "ArrowRight" || event.key === "ArrowLeft") {
      const open = event.key === "ArrowRight";
      if (!tree.below(id).length || isOpen(id) === open) return;
      event.preventDefault();
      setOpen(id, open);
    }
  }

  const row = (page: PageTitle, level: number) => {
    const { id, title } = page;
    const inside = tree.below(id);
    const open = isOpen(id);
    const shown = id === current;
    return (
      <li key={id}>
        <div
          {...drag.row(id, title)}
          data-row={id}
          style={{ paddingLeft: `${(level - 1) * 14}px` }}
          className={`group relative flex h-10 items-center rounded-lg pr-1 text-[13px] lg:h-8 ${
            shown
              ? "bg-primary-soft font-medium text-primary"
              : `${inside.length ? "font-medium text-fg" : "text-fg-2"} hover:bg-surface-2 hover:text-fg`
          } ${drag.moving === id ? "opacity-50" : ""} ${drag.spot?.id === id ? MARKS[drag.spot.how] : ""}`}
        >
          {inside.length ? (
            <button
              type="button"
              className="grid h-full w-7 shrink-0 cursor-pointer place-items-center text-muted hover:text-fg"
              aria-expanded={open}
              aria-label={`Pages in ${title}`}
              onClick={() => setOpen(id, !open)}
            >
              <Icon name="chevronRight" className={`size-3.5 transition-transform ${open ? "rotate-90" : ""}`} />
            </button>
          ) : (
            <span aria-hidden className="grid w-7 shrink-0 place-items-center text-muted">
              <Icon name="file" className="size-3.5" />
            </span>
          )}
          <Link
            to={wikiHref(project, id)}
            draggable={false}
            onKeyDown={(event) => onKeyDown(event, id)}
            title={title}
            aria-current={shown ? "page" : undefined}
            className="flex h-full min-w-0 flex-1 items-center"
          >
            <span className="truncate">{title}</span>
          </Link>
          <button
            type="button"
            aria-haspopup="menu"
            aria-expanded={menu?.id === id}
            aria-label={`Actions of ${title}`}
            title="Add or move"
            className="btn btn-ghost btn-icon size-7 opacity-0 group-hover:opacity-100 focus-visible:opacity-100 aria-expanded:opacity-100 max-lg:opacity-100 pointer-coarse:opacity-100"
            onClick={(event) => setMenu(menu?.id === id ? null : { id, button: event.currentTarget })}
          >
            <span aria-hidden>⋯</span>
          </button>
        </div>
        {inside.length > 0 && open && <ul>{inside.map((p) => row(p, level + 1))}</ul>}
      </li>
    );
  };

  /** One step among its neighbours; the menu stays for the next. */
  const step = (by: -1 | 1) => {
    const place = menu && stepped(tree, menu.id, by);
    return { stays: true, run: place && !busy ? () => onMove(menu.id, place, true) : undefined };
  };
  return (
    <>
      <ul aria-label="Pages" data-tree onDragLeave={drag.onLeave}>
        {tree.below(null).map((page) => row(page, 1))}
      </ul>
      {menu && asked && (
        <RowMenu
          key={menu.id}
          label={asked.title}
          button={menu.button}
          onClose={() => setMenu(null)}
          actions={[
            {
              icon: "plus",
              label: "New page inside",
              run: fits(tree, null, menu.id) ? () => onNewInside(menu.id) : undefined,
            },
            { icon: "arrowUp", label: "Move up", ...step(-1) },
            { icon: "arrowDown", label: "Move down", ...step(1) },
            { icon: "layers", label: "Move to…", run: () => onChoosePlace(menu.id) },
          ]}
        />
      )}
    </>
  );
}
