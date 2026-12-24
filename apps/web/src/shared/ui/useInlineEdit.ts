import { useCallback, useRef, useState } from "react";

/**
 * Whether a text is being edited in place. When its editor closes, the focus goes back to the button that opened it
 * (`button` is its ref), which is on the page again: otherwise the keyboard would start over from the top.
 */
export function useInlineEdit() {
  const [editing, setEditing] = useState(false);
  const back = useRef(false);
  const button = useCallback((el: HTMLButtonElement | null) => {
    if (!el || !back.current) return;
    back.current = false;
    el.focus();
  }, []);
  const open = useCallback(() => setEditing(true), []);
  const close = useCallback(() => {
    back.current = true;
    setEditing(false);
  }, []);
  return { editing, open, close, button };
}
