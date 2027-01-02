import { useLayoutEffect, useRef } from "react";

/** How far from its end, in pixels, the text still counts as read to the end. */
const NEAR = 24;

/** The text of a recording while it grows, only ever at its end. It follows the newest words, until who reads it
 * scrolls back. */
export function SoFar({ text }: { text: string }) {
  const box = useRef<HTMLTextAreaElement>(null);
  const follows = useRef(true);
  useLayoutEffect(() => {
    const at = box.current;
    if (!at) return;
    // Added at the end, not set as a new value, which would take away the caret and what is selected.
    const end = at.value.length;
    at.setRangeText(text.slice(end), end, end, "preserve");
    if (follows.current) at.scrollTop = at.scrollHeight;
  }, [text]);
  return (
    <textarea
      ref={box}
      readOnly
      aria-label="Text so far"
      className="input min-h-40 resize-y py-2 text-[15px]"
      rows={10}
      onScroll={({ currentTarget: at }) => {
        follows.current = at.scrollHeight - at.scrollTop - at.clientHeight < NEAR;
      }}
    />
  );
}
