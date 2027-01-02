import { type ReactNode, useEffect, useRef } from "react";

/** An item of a MoreMenu: a link or a button. */
export const MENU_ITEM =
  "flex w-full cursor-pointer items-center gap-2.5 rounded-md px-3 py-2 text-left text-sm hover:bg-surface-2";

/** A page's less frequent actions behind "⋯": a native <details>, closed by Escape, a click elsewhere or the focus
 * leaving it. Under a dialog one of its items opened it stays open, so the focus comes back to that item; Escape then
 * closes the dialog only. Put it last among a page's actions: it opens leftwards from there, or rightwards with
 * `rightwards`. `label`, `trigger` and
 * `triggerClassName` make it another menu, such as the ▾ of a split button. */
export function MoreMenu({
  children,
  label = "More actions",
  trigger,
  triggerClassName = "btn btn-icon",
  rightwards = false,
}: {
  children: ReactNode;
  label?: string;
  trigger?: ReactNode;
  triggerClassName?: string;
  rightwards?: boolean;
}) {
  const ref = useRef<HTMLDetailsElement>(null);
  // Listening while mounted, not from the toggle event, which comes a moment after the menu opens.
  useEffect(() => {
    const menu = ref.current;
    if (!menu) return;
    const onPointer = (event: PointerEvent) => {
      if (menu.open && !menu.contains(event.target as Node)) menu.open = false;
    };
    const onKey = (event: KeyboardEvent) => {
      if (!menu.open || event.key !== "Escape" || document.querySelector("dialog[open]")) return;
      menu.open = false;
      menu.querySelector("summary")?.focus();
    };
    document.addEventListener("pointerdown", onPointer);
    document.addEventListener("keydown", onKey);
    return () => {
      document.removeEventListener("pointerdown", onPointer);
      document.removeEventListener("keydown", onKey);
    };
  }, []);
  return (
    <details
      ref={ref}
      className="relative"
      onBlur={(e) => {
        const to = e.relatedTarget;
        // None: a click on what takes no focus, as a button in Safari; one outside closes the menu by itself.
        if (!to || e.currentTarget.contains(to)) return;
        if (document.querySelector("dialog[open]")) return;
        e.currentTarget.open = false;
      }}
    >
      <summary
        aria-label={label}
        title={label}
        className={`${triggerClassName} cursor-pointer list-none [&::-webkit-details-marker]:hidden`}
      >
        {trigger ?? (
          <span aria-hidden className="text-base leading-none">
            ⋯
          </span>
        )}
      </summary>
      <div className={`card absolute z-20 mt-1 min-w-44 p-1 shadow-lg ${rightwards ? "left-0" : "right-0"}`}>
        {children}
      </div>
    </details>
  );
}
