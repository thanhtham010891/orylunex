import { useEffect, useId, useRef, useState, type KeyboardEvent, type ReactNode } from "react";
import { useLocation, useNavigate } from "react-router";
import { Icon, type IconName } from "./Icon";
import { SectionTabContext } from "./sectionTab";

export interface Tab {
  /** Also the URL's hash that shows it (`#activity`). */
  id: string;
  icon: IconName;
  title: string;
  /** A Section, as it would stand alone: its title is the tab's, its count and actions move to the tab row. */
  content: ReactNode;
}

/**
 * Several Sections in one card, one shown at a time: tabs in the header row, the shown tab's actions at its right
 * (WAI-ARIA tabs: arrow keys, Home and End move between them). Every tab stays mounted, so each count is known.
 * The URL's hash names the shown tab: a link to `#activity` opens that tab and scrolls it into view. Another hash keeps
 * the tab that was shown.
 */
export function TabbedSection({ label, tabs }: { label: string; tabs: Tab[] }) {
  const location = useLocation();
  const navigate = useNavigate();
  const [row, setRow] = useState<HTMLDivElement | null>(null);
  const buttons = useRef(new Map<string, HTMLButtonElement>());
  const base = useId();
  const named = location.hash.slice(1);
  const isTab = tabs.some((t) => t.id === named);
  // A hash that names no tab (`#comments`, a place elsewhere on the page) keeps the tab that was shown.
  const [last, setLast] = useState(isTab ? named : tabs[0]?.id);
  if (isTab && named !== last) setLast(named);
  const current = isTab ? named : last;

  // A hash that names a tab (on arrival, or from a link on the page): that tab is scrolled into view. Not focused:
  // the browser would draw the keyboard's focus ring on a page nobody has typed on.
  useEffect(() => {
    buttons.current.get(named)?.scrollIntoView?.({ block: "nearest" });
  }, [named]);

  // On a phone the row scrolls: the counts, which load later, must not push the shown tab out of it.
  useEffect(() => {
    const tab = current === undefined ? undefined : buttons.current.get(current);
    const list = tab?.parentElement;
    if (!tab || !list) return;
    const observer = new ResizeObserver(() => {
      const hidden = tab.getBoundingClientRect().right - list.getBoundingClientRect().right;
      if (hidden > 0) list.scrollLeft += Math.ceil(hidden);
    });
    for (const el of [list, ...list.children]) observer.observe(el);
    return () => observer.disconnect();
  }, [current]);

  /** Shows a tab: its name replaces the hash, so Back leaves the page instead of going through the tabs. */
  function setSelected(id: string) {
    void navigate(
      { pathname: location.pathname, search: location.search, hash: `#${id}` },
      { replace: true, state: location.state as unknown },
    );
  }

  function onKey(event: KeyboardEvent, index: number) {
    const next = { ArrowRight: index + 1, ArrowLeft: index - 1, Home: 0, End: tabs.length - 1 }[event.key];
    if (next === undefined) return;
    event.preventDefault();
    const tab = tabs[(next + tabs.length) % tabs.length];
    if (!tab) return;
    setSelected(tab.id);
    buttons.current.get(tab.id)?.focus();
  }

  return (
    <section aria-label={label} className="card overflow-clip">
      <div
        ref={setRow}
        className="flex h-12 items-center gap-1 border-b border-line bg-surface-2 pr-4 pl-2 max-sm:pr-2"
      >
        <div
          role="tablist"
          aria-label={label}
          className="-mb-px flex h-12 min-w-0 flex-1 items-stretch gap-1 overflow-x-auto overflow-y-hidden [scrollbar-width:none]"
        >
          {tabs.map((tab, index) => (
            <button
              key={tab.id}
              ref={(el) => {
                if (el) buttons.current.set(tab.id, el);
                else buttons.current.delete(tab.id);
              }}
              type="button"
              role="tab"
              id={`${base}-${tab.id}-tab`}
              aria-controls={`${base}-${tab.id}-panel`}
              aria-selected={tab.id === current}
              tabIndex={tab.id === current ? 0 : -1}
              onClick={() => setSelected(tab.id)}
              onKeyDown={(event) => onKey(event, index)}
              className="flex shrink-0 cursor-pointer items-center gap-2 border-b-2 border-transparent px-2.5 text-sm font-semibold text-fg-2 hover:text-fg aria-selected:border-primary aria-selected:text-primary"
            >
              <Icon name={tab.icon} className="size-4 max-sm:hidden" />
              {tab.title}
              <span data-tab-count={tab.id} className="text-xs font-medium text-muted tabular-nums empty:hidden" />
            </button>
          ))}
        </div>
        <div data-tab-actions className="flex shrink-0 items-center gap-1" />
      </div>
      {tabs.map((tab) => (
        <div
          key={tab.id}
          role="tabpanel"
          id={`${base}-${tab.id}-panel`}
          aria-labelledby={`${base}-${tab.id}-tab`}
          hidden={tab.id !== current}
        >
          <SectionTabContext.Provider value={{ id: tab.id, active: tab.id === current, row }}>
            {tab.content}
          </SectionTabContext.Provider>
        </div>
      ))}
    </section>
  );
}
