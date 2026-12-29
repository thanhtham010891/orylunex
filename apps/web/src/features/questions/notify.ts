/** Notifications of this browser when more waits for the people, while they look elsewhere. Off until turned on. */
import { useEffect, useRef } from "react";
import type { ProjectScope } from "../../shared/lib/projectParam";
import { useCounts } from "./api";
import type { WaitingCount } from "./types";

/** While on: how much waited in each scope when a tab of this browser last looked. The tabs share it. */
const KEY = "orylunex.notify";
/** Web Locks, which every browser has where it has notifications: held while a tab compares and keeps the counts. */
const COMPARING = "orylunex.notify";
/** Held by the tab that has the focus, which tells the others that somebody looks. */
const LOOKED_AT = "orylunex.looked-at";

const written = (counts: WaitingCount[]) =>
  JSON.stringify(Object.fromEntries(counts.map((c) => [c.project ?? "none", c.waiting])));

function kept(): string | null {
  try {
    return localStorage.getItem(KEY);
  } catch {
    return null;
  }
}

/** False when the browser does not let it be kept: its storage is full or blocked. */
function keep(counts: string): boolean {
  try {
    localStorage.setItem(KEY, counts);
    return true;
  } catch {
    return false;
  }
}

/** How much waited in a scope, by what is kept; nothing when that cannot be read. */
function waitedIn(before: string, scope: ProjectScope): number {
  try {
    const counts: unknown = JSON.parse(before);
    const count: unknown = typeof counts === "object" && counts !== null ? Reflect.get(counts, String(scope)) : 0;
    return typeof count === "number" ? count : 0;
  } catch {
    return 0;
  }
}

/** Whether this browser can show any: phones only do for apps with a service worker, and `http` on a network never does. */
const able = () => window.isSecureContext && "Notification" in window && !/Android/.test(navigator.userAgent);

export const isNotifying = () => able() && Notification.permission === "granted" && kept() !== null;

export function stopNotifying() {
  localStorage.removeItem(KEY);
}

/**
 * Asks the browser for its permission, then `read`s what waits already, which is no news. Returns why there will be no
 * notifications, or null when they are on.
 */
export async function startNotifying(read: () => Promise<WaitingCount[]>): Promise<string | null> {
  if (!window.isSecureContext)
    return "Notifications need https, or Orylunex opened on the machine it runs on (127.0.0.1). The number on the tab still works.";
  if (!able()) return "This browser cannot show notifications. The number on the tab still works.";
  if ((await Notification.requestPermission()) !== "granted")
    return "This browser did not allow notifications. Try again, or allow them for this site in the browser's settings.";
  if (!keep(written(await read())))
    return "This browser does not let Orylunex keep the choice. Allow this site to store data, then try again.";
  return null;
}

function show(title: string, waiting: number, scope: ProjectScope, open: () => void) {
  // `renotify`: the next one of a project takes the place of the last, and is announced all the same.
  const options: NotificationOptions & { renotify: boolean } = {
    body: waiting === 1 ? "1 thing waits for you" : `${waiting} things wait for you`,
    tag: `orylunex.waiting.${scope}`,
    renotify: true,
  };
  const notification = new Notification(title, options);
  notification.onclick = () => {
    window.focus();
    notification.close();
    open();
  };
}

/** Says to the other tabs that somebody looks at this one, for as long as it has the focus. */
function sayLookedAt(): () => void {
  let leave: (() => void) | undefined;
  function look() {
    if (leave) return;
    const left = new Promise<void>((resolve) => {
      leave = resolve;
    });
    void navigator.locks.request(LOOKED_AT, { mode: "shared" }, () => left);
  }
  function away() {
    leave?.();
    leave = undefined;
  }
  if (document.hasFocus()) look();
  window.addEventListener("focus", look);
  window.addEventListener("blur", away);
  return () => {
    away();
    window.removeEventListener("focus", look);
    window.removeEventListener("blur", away);
  };
}

/** Keeps the counts, and shows where more waits than what was kept, unless somebody looks at a tab. */
async function tell(counts: WaitingCount[], showOne: (scope: ProjectScope, waiting: number) => void) {
  const { held } = await navigator.locks.query();
  const lookedAt = document.hasFocus() || held?.some((lock) => lock.name === LOOKED_AT);
  // Nothing is awaited from here on: another tab, or turning them off, cannot come between.
  const before = kept();
  const now = written(counts);
  if (!isNotifying() || before === null || before === now) return;
  if (!keep(now) || lookedAt) return;
  for (const { project, waiting } of counts) {
    const scope = project ?? "none";
    if (waiting <= waitedIn(before, scope)) continue;
    try {
      showOne(scope, waiting);
    } catch {
      // The browser has notifications, but a page may not show one: they are not on after all.
      stopNotifying();
      return;
    }
  }
}

/**
 * Tells of each scope where more waits than before, once in all tabs: the first to read it compares, keeps and tells.
 * Says only how much, never what. Used once, by what is always there.
 */
export function useNotifyWaiting(nameOf: (scope: ProjectScope) => string, open: (scope: ProjectScope) => void) {
  const { data: counts } = useCounts();
  const use = useRef({ nameOf, open });
  useEffect(() => {
    use.current = { nameOf, open };
  });
  useEffect(() => {
    if (able()) return sayLookedAt();
  }, []);
  // Only when the counts were read anew: older ones would undo what another tab has kept since.
  useEffect(() => {
    if (!counts || !isNotifying()) return;
    const showOne = (scope: ProjectScope, waiting: number) => {
      show(use.current.nameOf(scope), waiting, scope, () => use.current.open(scope));
    };
    void navigator.locks.request(COMPARING, () => tell(counts, showOne));
  }, [counts]);
}
