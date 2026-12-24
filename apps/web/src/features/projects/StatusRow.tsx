import { LIMITS } from "../../shared/api/limits";
import { Icon } from "../../shared/ui/Icon";
import { PROJECT_COLORS, type ProjectColor, type ProjectStatusInput } from "./types";

/** One status of a list being edited: its name, color and place in its category. On a phone the name takes a line of
 * its own, above its color and buttons. */
export function StatusRow({
  row,
  nameId,
  place,
  first,
  last,
  onChange,
  onMove,
  onRemove,
}: {
  row: ProjectStatusInput;
  nameId: string;
  /** "2 in Open", for its name. */
  place: string;
  first: boolean;
  last: boolean;
  onChange: (patch: Partial<ProjectStatusInput>) => void;
  onMove: (step: -1 | 1) => void;
  onRemove: () => void;
}) {
  return (
    <li className="flex items-center gap-2 max-sm:flex-wrap">
      <span aria-hidden className="size-3 shrink-0 rounded-full" style={{ background: PROJECT_COLORS[row.color] }} />
      <input
        id={nameId}
        className="input h-8 min-w-0 flex-1 max-sm:basis-[calc(100%-1.25rem)]"
        aria-label={`Name of status ${place}`}
        maxLength={LIMITS.statusName}
        value={row.name}
        placeholder="Status name"
        onChange={(e) => onChange({ name: e.target.value })}
      />
      <select
        className="input h-8 w-28 max-sm:mr-auto max-sm:ml-5"
        aria-label={`Color of ${row.name || "the new status"}`}
        value={row.color}
        // The options are the keys of PROJECT_COLORS.
        onChange={(e) => onChange({ color: e.target.value as ProjectColor })}
      >
        {/* Object.keys of a Record keyed by a union gives exactly that union. */}
        {(Object.keys(PROJECT_COLORS) as ProjectColor[]).map((c) => (
          <option key={c} value={c}>
            {c.charAt(0).toUpperCase() + c.slice(1)}
          </option>
        ))}
      </select>
      <button
        type="button"
        className="btn btn-ghost btn-icon size-8"
        aria-label={`Move ${row.name || "status"} up`}
        // Not `disabled`, which would drop the focus of who moves a row to the end.
        aria-disabled={first}
        onClick={() => onMove(-1)}
      >
        <Icon name="arrowUp" className="size-4" />
      </button>
      <button
        type="button"
        className="btn btn-ghost btn-icon size-8"
        aria-label={`Move ${row.name || "status"} down`}
        aria-disabled={last}
        onClick={() => onMove(1)}
      >
        <Icon name="arrowDown" className="size-4" />
      </button>
      <button
        type="button"
        className="btn btn-quiet-danger btn-icon size-8"
        aria-label={`Delete ${row.name || "status"}`}
        title={first && last ? "Each category needs at least one status" : "Delete"}
        disabled={first && last}
        onClick={onRemove}
      >
        <Icon name="trash" className="size-4" />
      </button>
    </li>
  );
}
