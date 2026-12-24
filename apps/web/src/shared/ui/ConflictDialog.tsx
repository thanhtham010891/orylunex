import { useEffect, useId, useRef } from "react";

export interface ConflictRow {
  field: string;
  mine: string;
  theirs: string;
}

interface Props {
  open: boolean;
  /** "task" or "project", used in the explanation. */
  what: string;
  /** Fields whose saved value differs from the form. */
  rows: ConflictRow[];
  busy?: boolean;
  onKeepMine: () => void;
  onUseTheirs: () => void;
  onClose: () => void;
}

/** Shown when saving a form fails because someone else saved the same object in the meantime. */
export function ConflictDialog({ open, what, rows, busy, onKeepMine, onUseTheirs, onClose }: Props) {
  const ref = useRef<HTMLDialogElement>(null);
  const titleId = useId();

  useEffect(() => {
    const dialog = ref.current;
    if (!dialog) return;
    if (open && !dialog.open) dialog.showModal();
    if (!open && dialog.open) dialog.close();
  }, [open]);

  return (
    <dialog
      ref={ref}
      aria-labelledby={titleId}
      data-testid="conflict-dialog"
      onCancel={(event) => {
        event.preventDefault();
        onClose();
      }}
      className="m-auto w-[min(600px,calc(100vw-32px))] rounded-xl border border-line bg-surface p-5 text-fg shadow-lg"
    >
      <h2 id={titleId} className="mb-1.5 text-base font-semibold">
        This {what} was changed by someone else
      </h2>
      <p className="mb-4 text-fg-2">
        A newer version was saved after you started editing. Choose which values to keep.
      </p>

      {rows.length > 0 ? (
        <div className="mb-5 max-h-[50vh] overflow-auto rounded-lg border border-line">
          <table className="w-full table-fixed text-left text-sm">
            <thead className="bg-surface-2 text-xs font-semibold text-muted">
              <tr>
                <th scope="col" className="w-[22%] px-3 py-2">
                  Field
                </th>
                <th scope="col" className="px-3 py-2">
                  Your changes
                </th>
                <th scope="col" className="px-3 py-2">
                  Latest saved
                </th>
              </tr>
            </thead>
            <tbody>
              {rows.map((row) => (
                <tr key={row.field} className="border-t border-line align-top">
                  <th scope="row" className="px-3 py-2 font-semibold">
                    {row.field}
                  </th>
                  <td className="px-3 py-2 break-words whitespace-pre-wrap">{row.mine}</td>
                  <td className="px-3 py-2 break-words whitespace-pre-wrap">{row.theirs}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      ) : (
        <p className="mb-5 rounded-lg bg-surface-2 px-3 py-2 text-sm text-fg-2">
          The latest version already has the same values as your form.
        </p>
      )}

      <div className="flex flex-wrap justify-end gap-2.5">
        <button type="button" className="btn" disabled={busy} onClick={onUseTheirs}>
          Use latest version
        </button>
        <button type="button" className="btn btn-primary" disabled={busy} onClick={onKeepMine}>
          Keep my changes
        </button>
      </div>
    </dialog>
  );
}

/** Shorten long values for the comparison table. */
export function preview(value: string, empty = "—", max = 200): string {
  if (!value.trim()) return empty;
  return value.length > max ? `${value.slice(0, max)}…` : value;
}
