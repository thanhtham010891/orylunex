import { useState, type ReactElement } from "react";
import { describeError } from "../api/errors";
import { versionConflict } from "../api/http";
import { ConflictDialog, type ConflictRow } from "./ConflictDialog";
import { useToast } from "./Toast";
import { useUnsavedGuard } from "./useUnsavedGuard";

interface Versioned {
  id: number;
  version: number;
}

interface Options<T extends Versioned, V> {
  /** The saved object being edited, as its query has it now; null when creating. */
  saved: T | null;
  /** The form's values for a saved object, or for a new one (null). */
  valuesOf: (saved: T | null) => V;
  /** "task", "project" or "schedule", for the conflict dialog. */
  what: string;
  /** Sends the values, based on `base` (null when creating), and resolves to the saved object. */
  save: (base: T | null, values: V) => Promise<T>;
  busy: boolean;
  /** The fields whose values differ between the form and the latest saved object. */
  diff: (values: V, latest: T) => ConflictRow[];
  onSaved: (saved: T) => void;
  /** Takes an error other than a conflict, as one to show next to a field; returns false to show it on the form. */
  onError?: (err: unknown) => boolean;
  /** Called when the form takes the latest saved values, so field errors can be cleared. */
  onReload?: () => void;
}

export interface VersionedForm<V> {
  values: V;
  /** Changes some of the values. */
  set: (patch: Partial<V>) => void;
  /** Saves the values against the version the form is based on. Validate before calling it. */
  submit: () => Promise<void>;
  /** The error of the last save, to show at the top of the form (`FormAlert`). */
  error: string;
  /** The conflict dialog and the question asked before leaving with changes, to render once in the form. */
  dialog: ReactElement;
}

const same = (a: unknown, b: unknown) => JSON.stringify(a) === JSON.stringify(b);

/**
 * What every form of a versioned object does: it saves with the version it
 * is based on; on a `409` it keeps the latest object and shows `ConflictDialog`; "keep my changes" saves again against
 * the latest version, and "use latest version" loads it into the form. While the form has no edits of its own, it
 * follows a newer saved version. Once it has some, it asks before they are lost, and it takes a newer version only when
 * that changed none of its fields (as after saving a project's statuses): there is nothing to overwrite.
 */
export function useVersionedForm<T extends Versioned, V>(options: Options<T, V>): VersionedForm<V> {
  const { saved, valuesOf, what, save, busy, diff, onSaved, onError, onReload } = options;
  const toast = useToast();
  const [values, setValues] = useState<V>(() => valuesOf(saved));
  /** The values the form started from, or took from the latest version: others are unsaved changes. */
  const [clean, setClean] = useState<V>(values);
  const guard = useUnsavedGuard(!same(values, clean));
  /** The saved version this form is based on; replaced when a conflict is resolved. */
  const [base, setBase] = useState<T | null>(saved);
  const [conflict, setConflict] = useState<T | null>(null);
  const [error, setError] = useState("");

  if (saved && base && saved.version > base.version && !conflict) {
    if (same(values, valuesOf(base))) {
      setBase(saved);
      setValues(valuesOf(saved));
      setClean(valuesOf(saved));
    } else if (same(valuesOf(saved), valuesOf(base))) {
      setBase(saved);
    }
  }

  async function send(against: T | null) {
    setError("");
    try {
      const result = await save(against, values);
      // The page may stay open after a save: what was saved is no longer a change; what was typed meanwhile is.
      setBase(result);
      setClean(valuesOf(result));
      setValues((current) => (same(current, values) ? valuesOf(result) : current));
      onSaved(result);
    } catch (err) {
      const latest = versionConflict<T>(err);
      if (latest) setConflict(latest);
      else if (!onError?.(err)) setError(describeError(err));
    }
  }

  function keepMine() {
    if (!conflict) return;
    setBase(conflict);
    setClean(valuesOf(conflict));
    setConflict(null);
    void send(conflict);
  }

  function takeLatest() {
    if (!conflict) return;
    setValues(valuesOf(conflict));
    setClean(valuesOf(conflict));
    setBase(conflict);
    setConflict(null);
    onReload?.();
    toast("Loaded the latest version");
  }

  return {
    values,
    set: (patch) => setValues((current) => ({ ...current, ...patch })),
    submit: () => send(base),
    error,
    dialog: (
      <>
        <ConflictDialog
          open={conflict !== null}
          what={what}
          rows={conflict ? diff(values, conflict) : []}
          busy={busy}
          onKeepMine={keepMine}
          onUseTheirs={takeLatest}
          onClose={() => setConflict(null)}
        />
        {guard}
      </>
    ),
  };
}
