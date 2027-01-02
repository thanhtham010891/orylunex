import { useEffect, useRef, useState } from "react";
import { useNavigate } from "react-router";
import { focusOnce } from "../../shared/lib/focus";
import { takesKeys } from "../../shared/lib/keys";
import { mayLeave } from "../../shared/lib/popGuard";
import { wikiHref } from "../../shared/lib/wikiHref";
import { Icon } from "../../shared/ui/Icon";
import { MovePage } from "./MovePage";
import { PageTree } from "./PageTree";
import { SearchResults } from "./SearchResults";
import { pathTo, type Tree } from "./tree";
import { useMoving } from "./useMoving";

/** Words are looked for once nobody has typed for this long. */
const PAUSE_MS = 200;

/** What is beside the app's sidebar on a large screen, at full height; its place is that of the sidebar's edge. */
const BESIDE =
  "lg:fixed lg:inset-y-0 lg:left-(--side) lg:z-[5] lg:border-y-0 lg:border-l-0 lg:rounded-none lg:shadow-none";

/**
 * The pages of the wiki and the search in them, beside the page shown. `folded`: on a large screen only a strip is left,
 * which opens it again. What was typed and which folders are closed stay from page to page.
 */
export function WikiSide({
  project,
  tree,
  current,
  folded,
  onFold,
  className = "",
}: {
  project: number;
  tree: Tree;
  current?: number;
  folded: boolean;
  onFold: () => void;
  className?: string;
}) {
  const navigate = useNavigate();
  const { move, busy } = useMoving(tree);
  const [choosing, setChoosing] = useState<number | null>(null);
  const [typed, setTyped] = useState("");
  const [words, setWords] = useState("");
  useEffect(() => {
    const timer = setTimeout(() => setWords(typed.trim()), PAUSE_MS);
    return () => clearTimeout(timer);
  }, [typed]);
  const search = useRef<HTMLInputElement>(null);
  const clear = () => {
    setTyped("");
    setWords("");
    search.current?.focus();
  };

  // Every folder is open until somebody closes it; those above the page shown open again.
  const [closed, setClosed] = useState<ReadonlySet<number>>(new Set());
  const [shown, setShown] = useState<number>();
  if (current !== shown && (current === undefined || tree.page(current))) {
    setShown(current);
    const above = current === undefined ? [] : pathTo(tree, current).map((p) => p.id);
    setClosed(new Set([...closed].filter((id) => !above.includes(id))));
  }
  const setOpen = (id: number, open: boolean) =>
    setClosed((all) => new Set(open ? [...all].filter((other) => other !== id) : [...all, id]));

  const list = useRef<HTMLDivElement>(null);
  useEffect(() => {
    list.current?.querySelector("[aria-current=page]")?.scrollIntoView?.({ block: "nearest" });
  }, [current]);

  const add = (inside?: number) => {
    const to = `${wikiHref(project, "new")}${inside === undefined ? "" : `?in=${inside}`}`;
    if (mayLeave(to)) void navigate(to);
  };

  // The button that folds goes away with what it folds: the focus goes to the other one, or to the search.
  const foldButton = useRef<HTMLButtonElement>(null);
  const next = useRef<typeof foldButton | typeof search>(null);
  const fold = (to: typeof foldButton | typeof search = foldButton) => {
    next.current = to;
    onFold();
  };
  useEffect(() => {
    focusOnce(next.current?.current ?? null);
    next.current = null;
  }, [folded]);
  // "/" reaches a search that shows by itself (aria-keyshortcuts); a folded one opens first.
  useEffect(() => {
    if (!folded) return;
    const onKey = (event: KeyboardEvent) => {
      if (event.key !== "/" || event.ctrlKey || event.metaKey || event.altKey || event.repeat) return;
      if (search.current?.getClientRects().length || takesKeys(event.target)) return;
      if (document.querySelector("dialog[open]")) return;
      event.preventDefault();
      next.current = search;
      onFold();
    };
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [folded, onFold]);
  const foldingButton = (label: string, here: boolean) => (
    <button
      ref={here ? foldButton : undefined}
      type="button"
      className="btn btn-ghost btn-icon size-7 max-lg:hidden"
      aria-label={label}
      title={label}
      onClick={() => fold()}
    >
      <Icon name="chevronRight" className={`size-3.5 ${folded ? "" : "rotate-180"}`} />
    </button>
  );

  return (
    <>
      {folded && (
        <div className={`card flex w-10 flex-col items-center gap-2 pt-3 max-lg:hidden ${BESIDE}`}>
          {foldingButton("Show the pages", folded)}
          {/* The strip is as good as its button for the mouse. */}
          <button
            type="button"
            tabIndex={-1}
            aria-hidden="true"
            className="flex w-full flex-1 cursor-pointer items-center gap-2 text-xs font-medium text-muted [writing-mode:vertical-rl] hover:text-fg"
            onClick={() => fold()}
          >
            <Icon name="book" className="size-3.5" />
            Pages
          </button>
        </div>
      )}
      <section
        aria-label="Pages of the wiki"
        className={`card flex flex-col md:max-lg:sticky md:max-lg:top-6 md:max-lg:max-h-[calc(100vh-48px)] lg:w-[272px] ${BESIDE} ${folded ? "lg:hidden" : ""} ${className}`}
      >
        <div className="flex h-12 shrink-0 items-center gap-2.5 pr-2 pl-3.5">
          <Icon name="book" className="size-4 text-primary" />
          <h2 className="text-[15px] font-semibold">Pages</h2>
          <div className="ml-auto flex items-center">
            <button type="button" className="btn btn-ghost btn-sm" onClick={() => add()}>
              <Icon name="plus" className="size-3.5" />
              New page
            </button>
            {foldingButton("Hide the pages", !folded)}
          </div>
        </div>
        <div className="relative shrink-0 px-2.5 pb-2">
          <Icon name="search" className="pointer-events-none absolute top-2.5 left-5 size-3.5 text-muted" />
          <input
            ref={search}
            type="text"
            inputMode="search"
            className="input h-8 px-8"
            aria-label="Search the wiki"
            aria-keyshortcuts="/"
            placeholder="Search the wiki…"
            autoComplete="off"
            maxLength={100}
            value={typed}
            onChange={(event) => setTyped(event.target.value)}
            onKeyDown={(event) => {
              if (event.key !== "Escape" || !typed) return;
              event.preventDefault();
              clear();
            }}
          />
          {typed && (
            <button
              type="button"
              className="btn btn-ghost btn-icon absolute top-0.5 right-3 size-7"
              aria-label="Clear the search"
              onClick={clear}
            >
              <Icon name="x" className="size-3.5" />
            </button>
          )}
        </div>
        <div ref={list} className="min-h-16 flex-1 overflow-y-auto px-2.5 pt-1 pb-3">
          {words ? (
            <SearchResults project={project} tree={tree} typed={words} current={current} onClear={clear} />
          ) : (
            <PageTree
              project={project}
              tree={tree}
              current={current}
              isOpen={(id) => !closed.has(id)}
              setOpen={setOpen}
              onMove={move}
              busy={busy}
              onNewInside={add}
              onChoosePlace={setChoosing}
            />
          )}
        </div>
      </section>
      {choosing !== null && tree.page(choosing) && (
        <MovePage
          tree={tree}
          id={choosing}
          onClose={() => setChoosing(null)}
          onMove={(parent_id) => move(choosing, { parent_id })}
        />
      )}
    </>
  );
}
