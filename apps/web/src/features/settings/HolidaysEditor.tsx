import { PanelHead } from "../../shared/ui/PanelHead";
import { useState, type FormEvent } from "react";
import { CONFLICT_TEXT, describeError } from "../../shared/api/errors";
import { adminOnly, versionConflict } from "../../shared/api/http";
import { LIMITS } from "../../shared/api/limits";
import { orgTodayIso } from "../../shared/lib/orgDate";
import { Icon } from "../../shared/ui/Icon";
import { FormActions, FormAlert } from "../../shared/ui/FormFields";
import { useActionToast } from "../../shared/ui/Toast";
import { useEditBase } from "../../shared/ui/useEditBase";
import { useUnsavedGuard } from "../../shared/ui/useUnsavedGuard";
import { useSetHolidays } from "./api";
import type { Holiday, OrgSettings } from "./types";

/** Offered to an org in Vietnam's time zone: its holidays on fixed solar dates; Tết and the Hùng Kings' day follow the lunar calendar. */
export const VIETNAM_FIXED: { monthDay: string; name: string }[] = [
  { monthDay: "01-01", name: "New Year's Day" },
  { monthDay: "04-30", name: "Reunification Day" },
  { monthDay: "05-01", name: "International Workers' Day" },
  { monthDay: "09-02", name: "National Day" },
];

const VIETNAM_ZONES = ["Asia/Ho_Chi_Minh", "Asia/Saigon"];

interface Row extends Holiday {
  /** Stable React key of the row. */
  key: number;
}

let nextKey = 1;
const toRows = (holidays: Holiday[]): Row[] => holidays.map((h) => ({ ...h, key: nextKey++ }));
const same = (a: Holiday[], b: Holiday[]) =>
  JSON.stringify(a.map(({ date, name, yearly }) => [date, name.trim(), yearly])) ===
  JSON.stringify(b.map(({ date, name, yearly }) => [date, name.trim(), yearly]));

/** What is wrong with the list, or "" (the API's rules). */
export function holidaysError(rows: Holiday[]): string {
  if (rows.length > LIMITS.holidays) return `At most ${LIMITS.holidays} holidays.`;
  for (const [i, row] of rows.entries()) {
    if (!/^\d{4}-\d{2}-\d{2}$/.test(row.date)) return "Every holiday needs a date.";
    const name = row.name.trim();
    if (!name) return "Every holiday needs a name.";
    if (name.length > LIMITS.holidayName) return `Names can be at most ${LIMITS.holidayName} characters.`;
    const other = rows
      .slice(0, i)
      .find((o) => o.date === row.date || ((o.yearly || row.yearly) && o.date.slice(5) === row.date.slice(5)));
    if (other) return `${other.name.trim() || "Another holiday"} and ${name} fall on the same day.`;
  }
  return "";
}

/**
 * The org's holidays: a list saved on its own (PUT /api/settings/holidays) with the settings' version.
 * `onLatest` hands the settings returned by a save, or the latest ones after a conflict, to the page. New `settings`
 * from the page (the latest, after a conflict of another section) are followed while the list is not edited; with
 * unsaved changes, saving loads them and says so rather than replace a list saved elsewhere.
 */
export function HolidaysEditor({
  settings,
  onLatest,
}: {
  settings: OrgSettings;
  onLatest: (latest: OrgSettings, conflict: boolean) => void;
}) {
  const save = useSetHolidays();
  const { toast, fail } = useActionToast();
  const [rows, setRows] = useState<Row[]>(() => toRows(settings.holidays));
  // The version sent is the page's, so it must not cover holidays other than those this list started from.
  const {
    base: saved,
    stale,
    take,
  } = useEditBase({
    latest: settings.holidays,
    equal: same,
    edited: (from) => !same(rows, from),
    onTake: (latest) => setRows(toRows(latest)),
  });
  const [error, setError] = useState("");
  const edited = !same(rows, saved);
  const guard = useUnsavedGuard(edited);

  const edit = (key: number, change: Partial<Holiday>) => {
    setRows((all) => all.map((r) => (r.key === key ? { ...r, ...change } : r)));
    setError("");
  };
  const year = orgTodayIso().slice(0, 4);
  const missing = VIETNAM_FIXED.filter((v) => !rows.some((r) => r.date.slice(5) === v.monthDay));

  const load = (latest: OrgSettings) => take(latest.holidays);

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setError("");
    const problem = holidaysError(rows);
    if (problem) return setError(problem);
    if (!edited) return toast("Nothing changed");
    if (stale) {
      load(settings);
      return toast(CONFLICT_TEXT, { type: "error" });
    }
    try {
      const holidays = rows.map(({ date, name, yearly }) => ({ date, name: name.trim(), yearly }));
      const latest = await save.mutateAsync({ version: settings.version, holidays });
      load(latest);
      onLatest(latest, false);
      toast("Holidays saved");
    } catch (err) {
      const latest = versionConflict<OrgSettings>(err);
      if (latest) {
        load(latest);
        onLatest(latest, true);
        fail(err);
      } else if (adminOnly(err)) {
        fail(err);
      } else {
        setError(describeError(err));
      }
    }
  }

  return (
    <form
      noValidate
      aria-label="Holidays"
      onSubmit={(e) => void onSubmit(e)}
      className="card mt-6 grid gap-4 px-4 py-5"
    >
      <PanelHead padded icon="calendar" title="Holidays" />
      <p className="hint">
        Days off besides the weekdays off: the critical path skips them and the timeline shades them. Add those that
        move from year to year, such as Easter or Tết, for each year.
      </p>
      <FormAlert message={error} />
      {rows.length > 0 ? (
        <ul aria-label="Holiday list" className="grid gap-2">
          {rows.map((row, i) => (
            <li key={row.key} className="flex flex-wrap items-center gap-2">
              <input
                type="date"
                aria-label={`Date of holiday ${i + 1}`}
                className="input w-40"
                value={row.date}
                onChange={(e) => edit(row.key, { date: e.target.value })}
              />
              <input
                aria-label={`Name of holiday ${i + 1}`}
                className="input min-w-0 flex-1"
                maxLength={LIMITS.holidayName}
                placeholder="Name, e.g. New Year's Day"
                value={row.name}
                onChange={(e) => edit(row.key, { name: e.target.value })}
              />
              <label className="flex items-center gap-1.5 text-[13px] text-fg-2">
                <input
                  type="checkbox"
                  checked={row.yearly}
                  onChange={(e) => edit(row.key, { yearly: e.target.checked })}
                />
                Every year
              </label>
              <button
                type="button"
                className="btn btn-ghost h-8 px-2"
                aria-label={`Remove ${row.name.trim() || `holiday ${i + 1}`}`}
                onClick={() => setRows((all) => all.filter((r) => r.key !== row.key))}
              >
                <Icon name="trash" className="size-4" />
              </button>
            </li>
          ))}
        </ul>
      ) : (
        <p className="text-[13px] text-muted">No holidays yet.</p>
      )}
      <div className="flex flex-wrap gap-2">
        <button
          type="button"
          className="btn"
          disabled={rows.length >= LIMITS.holidays}
          onClick={() => setRows((all) => [...all, { key: nextKey++, date: "", name: "", yearly: false }])}
        >
          <Icon name="plus" className="size-4" />
          Add holiday
        </button>
        {VIETNAM_ZONES.includes(settings.timezone) && (
          <button
            type="button"
            className="btn btn-ghost"
            disabled={missing.length === 0 || rows.length + missing.length > LIMITS.holidays}
            title={missing.length === 0 ? "1/1, 30/4, 1/5 and 2/9 are already in the list" : undefined}
            onClick={() =>
              setRows((all) => [
                ...all,
                ...toRows(missing.map((v) => ({ date: `${year}-${v.monthDay}`, name: v.name, yearly: true }))),
              ])
            }
          >
            Add Vietnam's fixed holidays
          </button>
        )}
      </div>
      <FormActions>
        <button type="submit" className="btn btn-primary" disabled={save.isPending}>
          Save holidays
        </button>
      </FormActions>
      {guard}
    </form>
  );
}
