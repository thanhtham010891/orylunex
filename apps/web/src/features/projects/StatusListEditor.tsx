import { PanelHead } from "../../shared/ui/PanelHead";
import { useEffect, useId, useState } from "react";
import { CONFLICT_TEXT, describeError } from "../../shared/api/errors";
import { adminOnly, versionConflict } from "../../shared/api/http";
import { LIMITS } from "../../shared/api/limits";
import { plural } from "../../shared/lib/format";
import { ConfirmDialog } from "../../shared/ui/ConfirmDialog";
import { FormAlert } from "../../shared/ui/FormFields";
import { Icon } from "../../shared/ui/Icon";
import { useActionToast } from "../../shared/ui/Toast";
import { useEditBase } from "../../shared/ui/useEditBase";
import { useUnsavedGuard } from "../../shared/ui/useUnsavedGuard";
import { StatusRow } from "./StatusRow";
import { CATEGORIES, type ProjectStatusInput, type StatusCategory } from "./types";

const QUIET =
  "opacity-0 transition-opacity group-focus-within/cat:opacity-100 group-hover/cat:opacity-100 pointer-coarse:opacity-100";

const CATEGORY_INFO: Record<StatusCategory, { label: string; hint: string }> = {
  open: { label: "Open", hint: "Not started. New tasks get the first one." },
  in_progress: { label: "In progress", hint: "Being worked on." },
  pending: { label: "Pending", hint: "Waiting or on hold: still unfinished, it still blocks and can be overdue." },
  done: { label: "Done", hint: "Finished. A blocked task cannot get one of these." },
};

/** A row of the editor; `key` is local, `id` is the saved status (absent for a new one). */
type Row = ProjectStatusInput & { key: string };

let nextKey = 0;
const rowsOf = (statuses: ProjectStatusInput[]): Row[] =>
  statuses.map((s) => ({ key: s.id ? `s${s.id}` : `d${nextKey++}`, ...s }));
const plain = (rows: ProjectStatusInput[]) =>
  JSON.stringify(rows.map(({ id, name, color, category }) => ({ id, name: name.trim(), color, category })));

const nameId = (key: string) => `status-name-${key}`;
const focusName = (key: string) => requestAnimationFrame(() => document.getElementById(nameId(key))?.focus());

/** What saving would do to tasks: for each removed status in use, its count and where its tasks go. */
interface Move {
  from: string;
  to: string;
  count: number;
}

/**
 * A list of statuses to edit, grouped by category, saved as a whole: a project's, or the org's default statuses.
 * `usage` counts the tasks per status id, to confirm moving tasks of deleted statuses;
 * without it no task is concerned. `save` resolves with the list saved, and rejects with a version conflict when the
 * list was changed elsewhere. A new `statuses` (a refetch) is followed while nothing is edited; with unsaved changes it
 * is a change saved elsewhere, so saving loads it and says so rather than replace it.
 */
export function StatusListEditor({
  statuses,
  title = "Statuses",
  intro,
  usage,
  save,
  busy,
  onChanged,
}: {
  statuses: ProjectStatusInput[];
  title?: string;
  intro: string;
  usage?: () => Promise<Record<string, number>>;
  save: (statuses: ProjectStatusInput[]) => Promise<ProjectStatusInput[]>;
  busy: boolean;
  /** Told whether the list has unsaved changes. Must be stable. */
  onChanged?: (changed: boolean) => void;
}) {
  const [rows, setRows] = useState<Row[]>(() => rowsOf(statuses));
  // The list the edit started from: the rows are compared with it, not with the latest `statuses`.
  const {
    base,
    stale,
    take: load,
  } = useEditBase({
    latest: statuses,
    equal: (a, b) => plain(a) === plain(b),
    edited: (from) => plain(rows) !== plain(from),
    onTake: (latest) => setRows(rowsOf(latest)),
  });
  const [error, setError] = useState("");
  const [moves, setMoves] = useState<Move[] | null>(null);
  const { toast, fail } = useActionToast();
  const headingId = useId();

  const changed = plain(rows) !== plain(base);
  const guard = useUnsavedGuard(changed);
  useEffect(() => {
    onChanged?.(changed);
  }, [changed, onChanged]);
  const update = (key: string, patch: Partial<Row>) =>
    setRows((all) => all.map((r) => (r.key === key ? { ...r, ...patch } : r)));

  function move(row: Row, step: -1 | 1) {
    setRows((all) => {
      const group = all.filter((r) => r.category === row.category);
      const i = group.findIndex((r) => r.key === row.key);
      const j = i + step;
      const [a, b] = [group[i], group[j]];
      if (!a || !b) return all;
      [group[i], group[j]] = [b, a];
      return CATEGORIES.flatMap((c) => (c === row.category ? group : all.filter((r) => r.category === c)));
    });
  }

  function add(category: StatusCategory) {
    const key = `new${nextKey++}`;
    const row: Row = { key, name: "", color: "slate", category };
    setRows((all) =>
      CATEGORIES.flatMap((c) => [...all.filter((r) => r.category === c), ...(c === category ? [row] : [])]),
    );
    focusName(key);
  }

  /** Its button goes with it: the focus goes on to the name of `next`. */
  function remove(row: Row, next: Row | undefined) {
    setRows((all) => all.filter((r) => r.key !== row.key));
    if (next) focusName(next.key);
  }

  /** The list was saved elsewhere since the edit started: it is loaded instead of replaced. */
  function takeNewer() {
    load(statuses);
    toast(CONFLICT_TEXT, { type: "error" });
  }

  /** Checks the names, then asks before moving tasks out of deleted statuses. */
  async function onSave() {
    setError("");
    if (stale) return takeNewer();
    const names = rows.map((r) => r.name.trim());
    if (names.some((n) => !n)) return setError("Every status needs a name.");
    const folded = names.map((n) => n.toLowerCase().normalize("NFC"));
    if (new Set(folded).size !== folded.length) return setError("Status names must be unique in the list.");
    const kept = new Set(rows.map((r) => r.id));
    const removed = base.filter((s) => s.id && !kept.has(s.id));
    let counts: Record<string, number> = {};
    if (removed.length && usage) {
      try {
        counts = await usage();
      } catch (err) {
        return setError(describeError(err));
      }
    }
    const pending = removed
      .filter((s) => (counts[String(s.id)] ?? 0) > 0)
      .map((s) => ({
        from: s.name,
        to: rows.find((r) => r.category === s.category)?.name.trim() ?? "",
        count: counts[String(s.id)] ?? 0,
      }));
    if (pending.length) setMoves(pending);
    else await submit();
  }

  async function submit() {
    setMoves(null);
    if (stale) return takeNewer(); // again: it can change while the dialog is open
    try {
      load(
        await save(
          rows.map(({ id, name, color, category }) => ({ ...(id ? { id } : {}), name: name.trim(), color, category })),
        ),
      );
      toast("Statuses saved");
    } catch (err) {
      // After a conflict the owner loads the latest list and this editor starts again, so the text is a toast.
      if (versionConflict(err) || adminOnly(err)) fail(err);
      else setError(describeError(err));
    }
  }

  return (
    <section aria-labelledby={headingId} className="card mt-6 grid gap-5 px-4 py-5">
      <PanelHead padded id={headingId} icon="checklist" title={title} />
      <p className="text-[13px] text-fg-2">{intro}</p>
      <FormAlert message={error} />

      {CATEGORIES.map((category) => {
        const group = rows.filter((r) => r.category === category);
        return (
          // A small + beside a category's name adds a status; what the category means shows while it is pointed at or
          // has the focus (always on a touch screen): four of each at once were more than the statuses.
          // Named by the category alone: the + and the meaning in its legend would make every group's name long.
          <fieldset key={category} className="group/cat grid gap-2" aria-labelledby={`${headingId}-${category}`}>
            <legend className="mb-1 flex items-center gap-1">
              <span id={`${headingId}-${category}`} className="text-sm font-semibold">
                {CATEGORY_INFO[category].label}
              </span>
              <button
                type="button"
                className="btn btn-ghost btn-icon size-6"
                aria-label={`Add a status to ${CATEGORY_INFO[category].label}`}
                title={
                  rows.length >= LIMITS.projectStatuses ? `At most ${LIMITS.projectStatuses} statuses` : "Add status"
                }
                disabled={rows.length >= LIMITS.projectStatuses}
                onClick={() => add(category)}
              >
                <Icon name="plus" className="size-3.5" />
              </button>
              <span className={`ml-1 text-xs text-muted ${QUIET}`}>{CATEGORY_INFO[category].hint}</span>
            </legend>
            <ul className="grid gap-1.5 max-sm:gap-3">
              {group.map((row, i) => (
                <StatusRow
                  key={row.key}
                  row={row}
                  nameId={nameId(row.key)}
                  place={`${i + 1} in ${CATEGORY_INFO[category].label}`}
                  first={i === 0}
                  last={i === group.length - 1}
                  onChange={(patch) => update(row.key, patch)}
                  onMove={(step) => move(row, step)}
                  onRemove={() => remove(row, group[i + 1] ?? group[i - 1])}
                />
              ))}
            </ul>
          </fieldset>
        );
      })}

      <div className="flex justify-end gap-2 border-t border-line pt-4">
        <button type="button" className="btn btn-ghost" disabled={!changed || busy} onClick={() => load(statuses)}>
          Reset
        </button>
        <button type="button" className="btn btn-primary" disabled={!changed || busy} onClick={() => void onSave()}>
          Save statuses
        </button>
      </div>

      <ConfirmDialog
        open={moves !== null}
        title="Move tasks of deleted statuses?"
        message={(moves ?? []).map((m) => `${plural(m.count, "task")} in ${m.from} will move to ${m.to}.`).join(" ")}
        confirmText="Save statuses"
        danger={false}
        busy={busy}
        onCancel={() => setMoves(null)}
        onConfirm={() => void submit()}
      />
      {guard}
    </section>
  );
}
