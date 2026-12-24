import { useSyncExternalStore } from "react";

/* The light or dark theme of this browser: a personal choice, not an org setting. It follows
 * the system until the user picks the other one. index.html sets `data-theme` the same way before the first paint. */

export type Theme = "light" | "dark";

const KEY = "orylunex-theme";
const systemQuery = () => window.matchMedia("(prefers-color-scheme: dark)");
const systemTheme = (): Theme => (systemQuery().matches ? "dark" : "light");

/** The stored choice; null when there is none, or when the browser blocks storage. */
function chosen(): Theme | null {
  try {
    const value = localStorage.getItem(KEY);
    return value === "light" || value === "dark" ? value : null;
  } catch {
    return null;
  }
}

const current = (): Theme => (document.documentElement.dataset.theme === "dark" ? "dark" : "light");

const listeners = new Set<() => void>();

function apply(theme: Theme) {
  document.documentElement.dataset.theme = theme;
  listeners.forEach((listener) => listener());
}

/** Picking the system's own theme clears the choice, so the app follows the system again. */
export function setTheme(theme: Theme) {
  try {
    if (theme === systemTheme()) localStorage.removeItem(KEY);
    else localStorage.setItem(KEY, theme);
  } catch {
    // Storage is blocked: the choice lasts until the page is closed.
  }
  apply(theme);
}

function subscribe(listener: () => void) {
  const refresh = () => apply(chosen() ?? systemTheme());
  const system = systemQuery();
  listeners.add(listener);
  system.addEventListener("change", refresh);
  // Another tab changed the theme.
  window.addEventListener("storage", refresh);
  return () => {
    listeners.delete(listener);
    system.removeEventListener("change", refresh);
    window.removeEventListener("storage", refresh);
  };
}

export const useTheme = (): Theme => useSyncExternalStore(subscribe, current);
