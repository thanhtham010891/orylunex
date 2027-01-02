import { useId, useLayoutEffect, useRef, useState, type FocusEvent, type ReactNode } from "react";
import { plural } from "../lib/format";

/** The height of a line of text, about. */
const LINE = 20;

/**
 * A long text shown up to a height (about 30 lines), faded out at the bottom, with "Show all" below it. A shorter text
 * shows as it is, without the button. Moving the focus to something hidden, such as a link or a box of a task list,
 * opens it, so the keyboard never lands out of sight. `compact`: about 6 lines and a plain button, for a text among
 * others. `lines`: about 2 lines, for a text that is only there to remind. `counted`: the button says about how much is
 * hidden.
 */
export function Collapsible({
  children,
  compact: some = false,
  lines,
  counted = false,
}: {
  children: ReactNode;
  compact?: boolean;
  lines?: 2;
  counted?: boolean;
}) {
  const compact = some || lines === 2;
  const box = useRef<HTMLDivElement>(null);
  const id = useId();
  const [open, setOpen] = useState(false);
  /** How many pixels of it are hidden while it is folded. */
  const [hidden, setHidden] = useState(0);
  const long = hidden > 1;

  useLayoutEffect(() => {
    const el = box.current;
    if (!el || open) return;
    const measure = () => setHidden(el.scrollHeight - el.clientHeight);
    measure();
    const observer = new ResizeObserver(measure);
    observer.observe(el);
    if (el.firstElementChild) observer.observe(el.firstElementChild);
    return () => observer.disconnect();
  }, [open]);

  const folded = long && !open;

  function reveal(e: FocusEvent) {
    if (folded && e.target.getBoundingClientRect().bottom > e.currentTarget.getBoundingClientRect().bottom)
      setOpen(true);
  }

  function toggle() {
    setOpen(!open);
    // Folding back from far below: the text's start comes back into view, not a page further down.
    if (open) box.current?.scrollIntoView({ block: "nearest" });
  }

  return (
    <>
      <div
        ref={box}
        id={id}
        data-folded={folded || undefined}
        className={
          open
            ? undefined
            : `overflow-hidden data-[folded]:[mask-image:linear-gradient(to_bottom,black_85%,transparent)] ${lines ? "max-h-[47px]" : compact ? "max-h-36" : "max-h-[40rem]"}`
        }
        onFocus={reveal}
      >
        <div>{children}</div>
      </div>
      {long && (
        <div className={compact ? "mt-1" : "mt-3 flex justify-center"}>
          {/* Coloured and centred: a plain small button under a faded text went unseen. */}
          <button
            type="button"
            className={
              compact
                ? "inline-flex cursor-pointer items-center gap-1 text-xs font-medium text-primary hover:underline"
                : "btn rounded-full border-primary/30 bg-primary-soft px-4 text-primary hover:border-primary/50 hover:bg-primary-soft hover:brightness-95"
            }
            aria-expanded={open}
            aria-controls={id}
            onClick={toggle}
          >
            {open
              ? "Show less"
              : counted
                ? `Show all, about ${plural(Math.ceil(hidden / LINE), "more line")}`
                : "Show all"}
            <svg
              viewBox="0 0 16 16"
              aria-hidden="true"
              className={`size-3.5 transition-transform ${open ? "rotate-180" : ""}`}
              fill="none"
              stroke="currentColor"
              strokeWidth="2"
              strokeLinecap="round"
              strokeLinejoin="round"
            >
              <path d="m4 6 4 4 4-4" />
            </svg>
          </button>
        </div>
      )}
    </>
  );
}
