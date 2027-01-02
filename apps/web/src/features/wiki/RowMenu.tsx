import { type KeyboardEvent, useEffect, useLayoutEffect, useRef } from "react";
import { createPortal } from "react-dom";
import { focusOnce } from "../../shared/lib/focus";
import { Icon, type IconName } from "../../shared/ui/Icon";
import { MENU_ITEM } from "../../shared/ui/MoreMenu";

export interface RowAction {
  icon: IconName;
  label: string;
  /** What it does; none when it cannot be done here. */
  run?: () => void;
  /** The menu stays, to do it again. */
  stays?: boolean;
}

const EDGE = 8;

/**
 * The menu of one row of the tree, over the page: inside the tree, which scrolls, its end would be cut off. It closes by
 * Escape, a press elsewhere, Tab, the wheel, which scrolls the tree under it, or when the page changes its size. `button`: what opened it, which gets the focus back.
 */
export function RowMenu({
  label,
  button,
  actions,
  onClose,
}: {
  label: string;
  button: HTMLElement;
  actions: RowAction[];
  onClose: () => void;
}) {
  const box = useRef<HTMLDivElement>(null);

  // After each render: a page moved up or down takes the menu along.
  useLayoutEffect(() => {
    const menu = box.current;
    if (!menu) return;
    const at = button.getBoundingClientRect();
    const fitsBelow = at.bottom + menu.offsetHeight + EDGE < window.innerHeight;
    menu.style.top = `${fitsBelow ? at.bottom + 4 : Math.max(EDGE, at.top - menu.offsetHeight - 4)}px`;
    menu.style.left = `${Math.max(EDGE, Math.min(at.left, window.innerWidth - menu.offsetWidth - EDGE))}px`;
  });
  useEffect(() => {
    focusOnce(box.current?.querySelector("button:not([aria-disabled])") ?? null);
  }, []);
  useEffect(() => {
    const away = (event: PointerEvent) => {
      const at = event.target as Node;
      if (!box.current?.contains(at) && !button.contains(at)) onClose();
    };
    const scrolled = (event: WheelEvent) => {
      if (!box.current?.contains(event.target as Node)) onClose();
    };
    document.addEventListener("pointerdown", away);
    document.addEventListener("wheel", scrolled, { passive: true });
    window.addEventListener("resize", onClose);
    return () => {
      document.removeEventListener("pointerdown", away);
      document.removeEventListener("wheel", scrolled);
      window.removeEventListener("resize", onClose);
    };
  }, [button, onClose]);

  function onKeyDown(event: KeyboardEvent) {
    const items = [...(box.current?.querySelectorAll("button") ?? [])];
    const at = items.indexOf(document.activeElement as HTMLButtonElement);
    const to = { ArrowDown: at + 1, ArrowUp: at - 1, Home: 0, End: -1 }[event.key];
    if (to !== undefined) {
      event.preventDefault();
      items.at(to % items.length)?.focus();
    } else if (event.key === "Escape" || event.key === "Tab") {
      event.preventDefault();
      button.focus();
      onClose();
    }
  }

  return createPortal(
    <div
      ref={box}
      role="menu"
      tabIndex={-1}
      aria-label={label}
      onKeyDown={onKeyDown}
      className="card fixed z-40 min-w-44 p-1 shadow-lg"
    >
      {actions.map(({ icon, label: name, run, stays }) => (
        <button
          key={name}
          type="button"
          role="menuitem"
          aria-disabled={!run || undefined}
          className={`${MENU_ITEM} aria-disabled:cursor-default aria-disabled:text-muted aria-disabled:opacity-60`}
          onClick={() => {
            if (!run) return;
            if (!stays) {
              button.focus(); // a dialog it opens gives the focus back to where it was
              onClose();
            }
            run();
          }}
        >
          <Icon name={icon} className="size-4 text-muted" />
          {name}
        </button>
      ))}
    </div>,
    document.body,
  );
}
