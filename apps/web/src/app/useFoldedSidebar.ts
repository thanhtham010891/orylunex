import { useCallback, useEffect, useState } from "react";

/* Whether the sidebar is folded to its icons on large screens: a personal choice of this browser, like the theme.
 * With another `key`, whether something beside it is. */

const SIDEBAR = "orylunex-sidebar";

/** The stored choice; unfolded when there is none, or when the browser blocks storage. */
function stored(key: string): boolean {
  try {
    return localStorage.getItem(key) === "folded";
  } catch {
    return false;
  }
}

/** Whether the sidebar is folded, and a function that folds or unfolds it; the choice is kept for the next visit. */
export function useFoldedSidebar(key = SIDEBAR): [boolean, () => void] {
  const [folded, setFolded] = useState(() => stored(key));
  useEffect(() => {
    try {
      if (folded) localStorage.setItem(key, "folded");
      else localStorage.removeItem(key);
    } catch {
      // Storage is blocked: the choice lasts until the page is closed.
    }
  }, [folded, key]);
  const toggle = useCallback(() => setFolded((was) => !was), []);
  return [folded, toggle];
}
