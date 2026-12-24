/* Lets a page see Back and Forward before React Router does. The browser calls the window's `popstate` listeners in
 * the order they were added, even capturing ones, so this one must be added before the router starts. */

interface Guard {
  /** Back or Forward. `stopImmediatePropagation` hides the event from the router. */
  onPop: (event: PopStateEvent) => void;
  /** Asks before going to `to`, and goes there itself. */
  onLeave: (to: string) => void;
}

/** The guards of the page, one per part with unsaved changes. The last one added decides. */
let guards: Guard[] = [];

/** Called once by main.tsx, before the app renders. */
export function listenBeforeRouter() {
  window.addEventListener("popstate", (event) => guards.at(-1)?.onPop(event));
}

/** Adds a guard; returns what removes it. */
export function guardPage(next: Guard): () => void {
  guards = [...guards, next];
  return () => {
    guards = guards.filter((g) => g !== next);
  };
}

/** Before a `navigate()` the user asked for outside a link (a key, Find): false when a part of the page with unsaved
 * changes asks first, and goes there itself. */
export function mayLeave(to: string): boolean {
  guards.at(-1)?.onLeave(to);
  return !guards.length;
}
