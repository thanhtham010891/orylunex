import { Suspense, useEffect } from "react";
import { useNavigate } from "react-router";
import { newTaskHref } from "../features/tasks";
import { takesKeys } from "../shared/lib/keys";
import { mayLeave } from "../shared/lib/popGuard";
import { ShortcutsHelp } from "./lazyPages";
import { useProjectShown } from "./projectShown";

/** Tailwind's `lg`: the screens where the sidebar shows, and folds. */
const LARGE_SCREEN = "(min-width: 64rem)";

/** ⌘ on a Mac, Ctrl elsewhere. */
export const MOD_KEY = /Mac|iPhone|iPad/.test(navigator.userAgent) ? "⌘" : "Ctrl";

/** The single-key shortcuts of the app, and the dialog that lists them. A field says which key focuses it with
 * `aria-keyshortcuts`, so the features do not depend on this. */
export function Shortcuts({
  open,
  onOpen,
  onFind,
  onFold = () => undefined,
}: {
  open: boolean;
  onOpen: (open: boolean) => void;
  /** Opens the finder; a state setter, so the listener is not added again on each render. */
  onFind: (open: boolean) => void;
  /** Folds or unfolds the sidebar (large screens); stable, like `onFind`. */
  onFold?: () => void;
}) {
  const navigate = useNavigate();
  const addTask = newTaskHref(useProjectShown());
  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      // ⌘K or Ctrl+K works while typing too, as in most apps; not over another dialog.
      if (event.key.toLowerCase() === "k" && (event.metaKey || event.ctrlKey) && !event.altKey && !event.shiftKey) {
        if (document.querySelector("dialog[open]")) return;
        event.preventDefault();
        onFind(true);
        return;
      }
      if (event.defaultPrevented || event.repeat || event.metaKey) return;
      // "[" and "?" need AltGr (Ctrl+Alt on Windows) or Option on some layouts: the key typed is what counts. A
      // letter with Ctrl or Alt is another shortcut.
      const symbol = event.key === "[" || event.key === "?";
      const altGr = event.getModifierState("AltGraph") || (event.altKey && !event.ctrlKey);
      if ((event.ctrlKey || event.altKey) && !(symbol && altGr)) return;
      if (takesKeys(event.target) || document.querySelector("dialog[open]")) return;
      if (event.key === "?") {
        event.preventDefault();
        onOpen(true);
      } else if (event.key === "[") {
        // The sidebar folds on large screens only; below, it is a drawer.
        if (!window.matchMedia(LARGE_SCREEN).matches) return;
        event.preventDefault();
        onFold();
      } else if (event.key === "/" || event.key === "n") {
        const field = document.querySelector<HTMLElement>(`[aria-keyshortcuts="${event.key}"]`);
        if (!field && event.key === "/") return;
        // Otherwise the key is typed in the field that takes the focus.
        event.preventDefault();
        // n follows the page's Add task link (on Milestones, New milestone); elsewhere it opens the form.
        if (field instanceof HTMLAnchorElement) field.click();
        else if (field) field.focus();
        else if (mayLeave(addTask)) void navigate(addTask);
      }
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [navigate, addTask, onOpen, onFind, onFold]);

  return open ? (
    <Suspense fallback={null}>
      <ShortcutsHelp onClose={() => onOpen(false)} />
    </Suspense>
  ) : null;
}
