import { useCallback, useEffect, useState } from "react";

/* Whether the sidebar is folded to its icons on large screens: a personal choice of this browser, like the theme. */

const KEY = "orylunex-sidebar";

/** The stored choice; unfolded when there is none, or when the browser blocks storage. */
function stored(): boolean {
  try {
    return localStorage.getItem(KEY) === "folded";
  } catch {
    return false;
  }
}

/** Whether the sidebar is folded, and a function that folds or unfolds it; the choice is kept for the next visit. */
export function useFoldedSidebar(): [boolean, () => void] {
  const [folded, setFolded] = useState(stored);
  useEffect(() => {
    try {
      if (folded) localStorage.setItem(KEY, "folded");
      else localStorage.removeItem(KEY);
    } catch {
      // Storage is blocked: the choice lasts until the page is closed.
    }
  }, [folded]);
  const toggle = useCallback(() => setFolded((was) => !was), []);
  return [folded, toggle];
}
