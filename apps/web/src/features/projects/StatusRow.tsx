import { LIMITS } from "../../shared/api/limits";
import { Icon } from "../../shared/ui/Icon";
import { ColorMenu } from "./ColorMenu";
import type { ProjectStatusInput } from "./types";

/** One status of a list being edited: its name, color and place in its category. */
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
    <li className="flex items-center gap-2 max-sm:gap-0.5">
      <ColorMenu of={row.name || "the new status"} color={row.color} onChange={(color) => onChange({ color })} />
      <input
        id={nameId}
        className="input h-8 min-w-0 flex-1 max-sm:mx-1.5"
        aria-label={`Name of status ${place}`}
        maxLength={LIMITS.statusName}
        value={row.name}
        placeholder="Status name"
        onChange={(e) => onChange({ name: e.target.value })}
      />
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
