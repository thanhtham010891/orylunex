import { useEffect, useRef, useState, type ReactNode } from "react";
import { createPortal } from "react-dom";
import { useNavigate } from "react-router";
import { guardPage } from "../lib/popGuard";
import { ConfirmDialog } from "./ConfirmDialog";

/** Where the user was going: a link's address, or a number of steps in the browser's history. */
type Target = { to: string } | { steps: number };

/** The position React Router keeps in each history entry; null for an entry it did not create. */
function positionOf(state: unknown): number | null {
  const idx = (state as { idx?: unknown } | null)?.idx;
  return typeof idx === "number" ? idx : null;
}

/** The in-app link a plain click would follow to another page, or null. */
function linkOf(event: MouseEvent): string | null {
  if (event.button !== 0 || event.metaKey || event.ctrlKey || event.shiftKey || event.altKey) return null;
  const link = event.target instanceof Element ? event.target.closest("a[href]") : null;
  if (!(link instanceof HTMLAnchorElement) || link.origin !== window.location.origin) return null;
  if ((link.target && link.target !== "_self") || link.hasAttribute("download")) return null;
  const to = link.pathname + link.search;
  return to === window.location.pathname + window.location.search ? null : to + link.hash;
}

/**
 * Asks before leaving a form whose changes are not saved (`dirty`): by a link, by Back or Forward, by a key or Find
 * (`mayLeave`), and, with the browser's own dialog, when the tab closes. `navigate()` is not stopped, so a form can move on after saving.
 * The dialog is no child of the form: one that is hidden meanwhile would hide it too, and the page would take no click.
 * Each part of a page that is saved on its own can have one; only one asks. Returns the dialog, to render once. React Router's `useBlocker` needs its data router, which adds 18 kB to the
 * first visit; this reads only the `idx` the router stores in `history.state`.
 */
export function useUnsavedGuard(dirty: boolean, message = "The changes you made here will be lost."): ReactNode {
  const navigate = useNavigate();
  const [target, setTarget] = useState<Target | null>(null);
  const leaving = useRef(false);

  useEffect(() => {
    if (!dirty) return;
    const here = positionOf(window.history.state);
    let returning = false;

    function onClick(event: MouseEvent) {
      // Another part of the page with unsaved changes has asked already.
      if (event.defaultPrevented) return;
      const to = linkOf(event);
      if (to === null) return;
      event.preventDefault();
      event.stopPropagation();
      setTarget({ to });
    }
    function onPopState(event: PopStateEvent) {
      if (leaving.current) return;
      if (returning) {
        returning = false;
        event.stopImmediatePropagation();
        return;
      }
      const there = positionOf(event.state);
      if (here === null || there === null || here === there) return;
      // The address has already changed: go back to the form's before the router hears of it, then ask.
      event.stopImmediatePropagation();
      returning = true;
      window.history.go(here - there);
      setTarget({ steps: there - here });
    }
    const onBeforeUnload = (event: BeforeUnloadEvent) => event.preventDefault();

    // Capture: before React's own listener, which the links use.
    document.addEventListener("click", onClick, true);
    const release = guardPage({ onPop: onPopState, onLeave: (to) => setTarget({ to }) });
    window.addEventListener("beforeunload", onBeforeUnload);
    return () => {
      document.removeEventListener("click", onClick, true);
      release();
      window.removeEventListener("beforeunload", onBeforeUnload);
    };
  }, [dirty]);

  function leave() {
    if (!target) return;
    setTarget(null);
    if ("to" in target) {
      void navigate(target.to);
    } else {
      leaving.current = true;
      window.history.go(target.steps);
    }
  }

  return createPortal(
    <ConfirmDialog
      open={target !== null}
      title="Leave without saving?"
      message={message}
      confirmText="Leave"
      cancelText="Keep editing"
      onConfirm={leave}
      onCancel={() => setTarget(null)}
    />,
    document.body,
  );
}
