import { type MouseEvent, useEffect, useRef, useState } from "react";
import { Link, useLocation } from "react-router";
import { useFollowWaiting, useWaitingCounts } from "../features/questions";
import { newTaskHref } from "../features/tasks";
import { plural } from "../shared/lib/format";
import { scoped } from "../shared/lib/projectParam";
import { useTitleCount } from "../shared/lib/useDocumentTitle";
import { Icon } from "../shared/ui/Icon";
import { Logo, LogoMark } from "../shared/ui/Logo";
import { Dot, FOLDED_TEXT, Navigation } from "./Navigation";
import { useProjectShown } from "./projectShown";
import { MOD_KEY } from "./Shortcuts";
import { ThemeToggle } from "./ThemeToggle";

function Brand({ folded = false }: { folded?: boolean }) {
  return (
    <Link to="/" aria-label="Orylunex home" className="rounded-lg px-1">
      {folded ? <LogoMark /> : <Logo />}
    </Link>
  );
}

/** "New" button with a choice of what to create, in the project shown. A native <details> keeps it keyboard accessible. */
function NewMenu() {
  const project = useProjectShown() ?? "none";
  const close = (event: MouseEvent<HTMLElement>) => event.currentTarget.closest("details")?.removeAttribute("open");
  const item = "flex items-center gap-2.5 rounded-md px-3 py-2 text-sm text-fg hover:bg-surface-2";
  return (
    <details className="group relative">
      <summary
        title="New"
        className="btn btn-primary w-full cursor-pointer list-none group-data-folded/side:px-0 [&::-webkit-details-marker]:hidden"
      >
        <Icon name="plus" className="size-4" />
        <span className={FOLDED_TEXT}>New</span>
      </summary>
      <div className="card absolute right-0 left-0 z-20 mt-1 min-w-44 p-1 shadow-lg max-lg:left-auto group-data-folded/side:right-auto">
        <Link to={newTaskHref(project)} className={item} onClick={close}>
          <Icon name="check" className="size-4 text-muted" />
          Task
        </Link>
        <Link to={scoped("/schedules/new", project)} className={item} onClick={close}>
          <Icon name="repeat" className="size-4 text-primary" />
          Schedule
        </Link>
        <Link to={newTaskHref(project, "milestone")} className={item} onClick={close}>
          <Icon name="diamond" className="size-4 text-primary" />
          Milestone
        </Link>
      </div>
    </details>
  );
}

/** The navigation on small screens: a modal panel from the left, rendered only while it is open. */
function Drawer({ onClose }: { onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    ref.current?.showModal();
  }, []);
  // close() gives the focus back to the menu button, then fires onClose.
  const close = () => ref.current?.close();

  // A link was followed, also one to the page already shown.
  const { key } = useLocation();
  const openedAt = useRef(key);
  useEffect(() => {
    if (key !== openedAt.current) ref.current?.close();
  }, [key]);

  return (
    <dialog
      ref={ref}
      aria-label="Menu"
      onClose={onClose}
      className="m-0 h-dvh max-h-none w-screen max-w-none bg-transparent text-fg"
    >
      <div className="flex h-full">
        <div className="flex w-72 max-w-[85vw] flex-col border-r border-line bg-sidebar">
          <div className="flex items-center justify-between gap-3 px-4 py-3">
            <Brand />
            <button type="button" className="btn btn-ghost btn-icon" aria-label="Close menu" onClick={close}>
              <Icon name="x" className="size-4" />
            </button>
          </div>
          <Navigation />
        </div>
        {/* A tap beside the panel closes it too; the keyboard has Escape and the button above. */}
        <button type="button" aria-hidden="true" tabIndex={-1} className="flex-1" onClick={close} />
      </div>
    </dialog>
  );
}

/** The app's navigation: a column on large screens; below, a bar with a menu button that opens it as a drawer. */
function FindButton({ onFind, className = "" }: { onFind: () => void; className?: string }) {
  return (
    <button
      type="button"
      aria-haspopup="dialog"
      aria-keyshortcuts="Meta+K Control+K"
      onClick={onFind}
      title={`Find (${MOD_KEY} K)`}
      className={`btn justify-start gap-2 max-lg:justify-center text-muted group-data-folded/side:justify-center group-data-folded/side:px-0 ${className}`}
    >
      <Icon name="search" className="size-4" />
      <span className={`flex-1 text-left max-lg:sr-only ${FOLDED_TEXT}`}>Find…</span>
      <kbd className="text-xs max-lg:hidden group-data-folded/side:hidden">{MOD_KEY} K</kbd>
    </button>
  );
}

export function Sidebar({
  folded,
  onFold,
  onShortcuts,
  onFind,
}: {
  /** On large screens: only the icons are shown (useFoldedSidebar). */
  folded: boolean;
  onFold: () => void;
  onShortcuts: () => void;
  onFind: () => void;
}) {
  const [open, setOpen] = useState(false);
  const { total: waiting } = useWaitingCounts();
  useTitleCount(waiting);
  useFollowWaiting();
  return (
    <>
      <div className="flex items-center gap-2 border-b border-line bg-sidebar px-3 py-2 lg:hidden">
        <button
          type="button"
          className="btn btn-ghost btn-icon"
          aria-label={waiting ? `Open menu, ${plural(waiting, "question")} waiting` : "Open menu"}
          aria-haspopup="dialog"
          onClick={() => setOpen(true)}
        >
          <span className="relative">
            <Icon name="menu" className="size-5" />
            {waiting > 0 && <Dot />}
          </span>
        </button>
        <Brand />
        <div className="ml-auto flex items-center gap-2">
          <FindButton onFind={onFind} className="btn-icon" />
          <ThemeToggle />
          <NewMenu />
        </div>
      </div>
      {open && <Drawer onClose={() => setOpen(false)} />}

      <aside
        aria-label="Sidebar"
        data-folded={folded || undefined}
        className="group/side hidden border-r border-line bg-sidebar lg:sticky lg:top-0 lg:flex lg:h-screen lg:flex-col"
      >
        <div className="flex items-center justify-between gap-3 px-3 pt-4 pb-3 group-data-folded/side:flex-col group-data-folded/side:px-2">
          <Brand folded={folded} />
          <ThemeToggle />
        </div>
        <div className="flex flex-col gap-2 px-3 pb-4 group-data-folded/side:px-2">
          <NewMenu />
          <FindButton onFind={onFind} className="w-full" />
        </div>
        <Navigation folded={folded} />
        {/* Two small buttons: the shortcuts are found once, then typed. */}
        <div className="mx-3 mb-3 flex justify-end gap-1 group-data-folded/side:mx-2 group-data-folded/side:flex-col">
          <button
            type="button"
            className="btn btn-ghost btn-icon text-[13px] text-muted"
            aria-label="Keyboard shortcuts"
            aria-haspopup="dialog"
            title="Keyboard shortcuts (?)"
            onClick={onShortcuts}
          >
            ?
          </button>
          <button
            type="button"
            className="btn btn-ghost btn-icon"
            aria-label={folded ? "Expand sidebar" : "Collapse sidebar"}
            aria-keyshortcuts="["
            title={folded ? "Expand sidebar ([)" : "Collapse sidebar ([)"}
            onClick={onFold}
          >
            <Icon name="chevronRight" className={`size-4 ${folded ? "" : "rotate-180"}`} />
          </button>
        </div>
      </aside>
    </>
  );
}
