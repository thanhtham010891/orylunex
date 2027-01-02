import { useState, type ReactNode } from "react";
import { formatDateTime, formatOrgDay } from "../lib/format";
import { ConfirmDialog } from "./ConfirmDialog";
import { Icon, type IconName } from "./Icon";
import { useActionToast } from "./Toast";

/** What every item in the trash has. */
export interface Trashed {
  id: number;
  title: string;
  deleted_at: string | null;
  purge_at?: string | null;
}

/** Deleting an item of the trash forever, for who may. */
export interface Purge<T> {
  run: (id: number) => Promise<unknown>;
  /** What deleting it forever removes. */
  warning: (item: T) => string;
  /** The toast once one is deleted forever, e.g. "Task deleted permanently". */
  done: string;
}

/**
 * Items of one kind in the trash: each can be restored and, with `purge`, deleted forever after a confirmation. The
 * feature that owns them gives what to show of each (`meta`) and the two actions.
 */
export function TrashedList<T extends Trashed>({
  items,
  label,
  icon,
  meta,
  restore,
  restoring,
  ask,
  purge,
}: {
  items: T[];
  /** The list's name, e.g. "Deleted tasks". */
  label: string;
  icon?: IconName;
  meta: (item: T) => ReactNode;
  restore: (id: number) => Promise<unknown>;
  restoring: boolean;
  /** Asks something about an item before it is restored: whether it does for this one, and restores it itself then. */
  ask?: (item: T) => boolean;
  purge?: Purge<T>;
}) {
  // `run` awaits the action: restoring or deleting the last item empties the trash, which unmounts this list before
  // the callbacks of `mutate` would run, so they would never show their toast.
  const { run } = useActionToast();
  const [pending, setPending] = useState<T | null>(null);
  // Who may no longer delete forever is asked nothing, nor again about the same item once they may.
  if (pending && !purge) setPending(null);
  if (!items.length) return null;
  return (
    <>
      <ul aria-label={label} className="card divide-y divide-line overflow-hidden">
        {items.map((item) => (
          <li key={item.id} data-id={item.id} className="flex flex-wrap items-center gap-4 px-4 py-3">
            {icon && <Icon name={icon} className="size-4 text-muted" />}
            <div className="min-w-0 flex-1">
              <p className="text-sm font-medium break-words text-fg-2">{item.title}</p>
              <div className="mt-1.5 flex flex-wrap items-center gap-1.5 text-xs text-muted">
                {meta(item)}
                <span>Deleted {formatDateTime(item.deleted_at)}</span>
                {item.purge_at && <span>· Removed permanently on {formatOrgDay(item.purge_at)}</span>}
              </div>
            </div>
            <div className="flex gap-2">
              <button
                type="button"
                className="btn btn-sm"
                aria-label={`Restore "${item.title}"`}
                disabled={restoring}
                onClick={() => ask?.(item) || void run(() => restore(item.id), `"${item.title}" restored`)}
              >
                <Icon name="rotate" className="size-3.5" />
                Restore
              </button>
              {purge && (
                <button
                  type="button"
                  className="btn btn-sm btn-quiet-danger"
                  aria-label={`Delete "${item.title}" forever`}
                  onClick={() => setPending(item)}
                >
                  Delete forever
                </button>
              )}
            </div>
          </li>
        ))}
      </ul>
      <ConfirmDialog
        open={pending !== null}
        title="Delete forever?"
        message={purge && pending ? `${purge.warning(pending)} This cannot be undone.` : ""}
        confirmText="Delete forever"
        onCancel={() => setPending(null)}
        onConfirm={() => {
          if (purge && pending) void run(() => purge.run(pending.id), purge.done);
          setPending(null);
        }}
      />
    </>
  );
}
