import type { ReactNode } from "react";
import { Icon } from "../../../shared/ui/Icon";
import { useListParams, type View, VIEWS } from "./listParams";

/** The tabs that switch a task list between its views (URL `view`), with `aside` at the end of their line. */
export function ViewTabs({ aside }: { aside?: ReactNode }) {
  const { view, update } = useListParams();
  return (
    <div className="mb-4 flex items-center gap-2 border-b border-line">
      {/* Not a scroll box: it would cut the focus ring and the underline that covers the line below. */}
      <div role="tablist" aria-label="View" className="flex flex-1 gap-1">
        {/* Object.keys of VIEWS are the View names. */}
        {(Object.keys(VIEWS) as View[]).map((v) => (
          <button
            key={v}
            type="button"
            role="tab"
            aria-selected={view === v}
            onClick={() => update("view", v === "list" ? null : v)}
            className="-mb-px flex h-9 cursor-pointer items-center gap-1.5 border-b-2 border-transparent px-3 text-[13px] font-medium text-fg-2 hover:text-fg aria-selected:border-primary aria-selected:text-fg"
          >
            {/* On a phone, the names alone: with the icons, the tabs and the overdue count do not fit one line. */}
            <Icon name={VIEWS[v].icon} className="size-4 max-sm:hidden" />
            {VIEWS[v].label}
          </button>
        ))}
      </div>
      {aside}
    </div>
  );
}
