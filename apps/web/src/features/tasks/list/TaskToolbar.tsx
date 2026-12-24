import { useId, useState } from "react";
import { STATUS_LABEL } from "../format";
import type { ProjectStatus } from "../../projects";
import type { SortKey, SortOrder, Status } from "../types";
import { SearchBox } from "./SearchBox";

type Sort = { label: string; sort: SortKey; order: SortOrder };
export const DEFAULT_SORT: Sort = { label: "Smart order", sort: "default", order: "asc" };
export const SORTS: Record<string, Sort> = {
  default: DEFAULT_SORT,
  due: { label: "Due date", sort: "due", order: "asc" },
  priority: { label: "Priority", sort: "priority", order: "desc" },
  title: { label: "Title (A–Z)", sort: "title", order: "asc" },
  newest: { label: "Newest first", sort: "created_at", order: "desc" },
  updated: { label: "Recently updated", sort: "updated_at", order: "desc" },
};
/** The boards of a project and of Home start in the order people give their cards; the list has no such order, as
 * it mixes the columns, and neither has the board of all tasks, as each project has its own. */
export const BOARD_SORTS: Record<string, Sort> = {
  manual: { label: "Manual order", sort: "manual", order: "asc" },
  ...SORTS,
};
export const STATUSES: Status[] = ["all", "open", "in_progress", "pending", "done"];

interface Props {
  /** The search applied, filters included, as it is written in the box ("#bug !high login"). */
  search: string;
  onSearch: (search: string) => void;
  sortKey: string;
  /** The orders to choose from; the first one is the default, left out of the URL. */
  sorts: Record<string, Sort>;
  /** Omitted on the board, whose columns are the statuses. */
  status?: Status;
  /** In a project: its statuses are the tabs (URL `status_id`) instead of the categories. */
  statuses?: ProjectStatus[];
  statusId?: number;
  /** Sets (or clears, with null) one URL parameter: sort or status. */
  onChange: (key: string, value: string | null) => void;
}

/** Search box (with the filters written in it), sort order and status tabs of a task list. On a phone only the search
 * box stays in view: the rest folds behind a button that says whether a status is chosen. */
export function TaskToolbar({ search, onSearch, sortKey, sorts, status, statuses, statusId, onChange }: Props) {
  const [open, setOpen] = useState(false);
  const filtersId = useId();
  const on = (statusId ?? (status && status !== "all")) ? 1 : 0;
  const tabs: { key: string; label: string; selected: boolean; select: () => void }[] = statuses?.length
    ? [
        { key: "all", label: "All", selected: !statusId, select: () => onChange("status_id", null) },
        ...statuses.map((s) => ({
          key: `s${s.id}`,
          label: s.name,
          selected: statusId === s.id,
          select: () => onChange("status_id", String(s.id)),
        })),
      ]
    : STATUSES.map((s) => ({
        key: s,
        label: s === "all" ? "All" : STATUS_LABEL[s],
        selected: status === s,
        select: () => onChange("status", s === "all" ? null : s),
      }));
  return (
    <div className="mb-3 flex flex-wrap items-start gap-2">
      <SearchBox applied={search} onApply={onSearch} />
      <button
        type="button"
        className="btn h-9 md:hidden"
        aria-expanded={open}
        aria-controls={filtersId}
        onClick={() => setOpen(!open)}
      >
        {on ? `Filters (${on})` : "Filters"}
      </button>
      <div
        id={filtersId}
        className={`flex-wrap items-center gap-2 max-md:basis-full md:contents ${open ? "flex" : "hidden"}`}
      >
        <select
          className="input w-auto"
          aria-label="Sort tasks"
          value={sortKey}
          onChange={(e) => onChange("sort", e.target.value === Object.keys(sorts)[0] ? null : e.target.value)}
        >
          {Object.entries(sorts).map(([key, s]) => (
            <option key={key} value={key}>
              {s.label}
            </option>
          ))}
        </select>
        {status && (
          <div
            role="tablist"
            aria-label="Filter tasks"
            className="inline-flex h-9 max-w-full items-center gap-0.5 overflow-x-auto rounded-lg border border-line bg-surface-2 p-0.5"
          >
            {tabs.map((t) => (
              <button
                key={t.key}
                type="button"
                role="tab"
                aria-selected={t.selected}
                onClick={t.select}
                className="h-full cursor-pointer rounded-md px-3 text-[13px] font-medium whitespace-nowrap text-fg-2 hover:text-fg aria-selected:bg-surface aria-selected:text-fg aria-selected:shadow-sm"
              >
                {t.label}
              </button>
            ))}
          </div>
        )}
      </div>
    </div>
  );
}
