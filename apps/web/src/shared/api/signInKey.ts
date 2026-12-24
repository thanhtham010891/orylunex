/**
 * The sign-in key of this browser: with the cookie, it makes the session. It is
 * kept in local storage, so every tab has it; and what tells the app that the session is over.
 */
const KEY = "orylunex.key";

/** The key while the browser blocks storage: it lasts until the page is closed. */
let unstored: string | null = null;

export function signInKey(): string | null {
  try {
    return localStorage.getItem(KEY) ?? unstored;
  } catch {
    return unstored;
  }
}

/** Keeps the key of a new session, or forgets the one kept (null). */
export function keepSignInKey(key: string | null) {
  unstored = null;
  told = false;
  try {
    if (key === null) localStorage.removeItem(KEY);
    else localStorage.setItem(KEY, key);
  } catch {
    unstored = key;
  }
}

const listeners = new Set<() => void>();
let told = false;

/** Calls `listener` when a request finds that the session is over: once until the next sign-in. */
export function onSignedOut(listener: () => void): () => void {
  listeners.add(listener);
  return () => void listeners.delete(listener);
}

/** A request sent with `key` was answered "signed out": news, unless another key took its place meanwhile. */
export function tellSignedOut(key: string | null) {
  if (told || key !== signInKey()) return;
  told = true;
  listeners.forEach((listener) => listener());
}

/** Calls `listener` when another tab signed in or out. */
export function onOtherTab(listener: () => void): () => void {
  const changed = (event: StorageEvent) => {
    if (event.key !== KEY && event.key !== null) return;
    told = false;
    listener();
  };
  window.addEventListener("storage", changed);
  return () => window.removeEventListener("storage", changed);
}
