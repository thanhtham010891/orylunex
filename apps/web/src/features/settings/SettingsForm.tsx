import { PanelHead } from "../../shared/ui/PanelHead";
import { TimeZoneField } from "../../shared/ui/TimeZoneField";
import { useState, type FormEvent } from "react";
import { describeError } from "../../shared/api/errors";
import { adminOnly, versionConflict } from "../../shared/api/http";
import { LIMITS } from "../../shared/api/limits";
import { formatDay, plural } from "../../shared/lib/format";
import { browserTimeZone, dateIn } from "../../shared/lib/orgDate";
import { written, zoneToday } from "../../shared/lib/zoneNames";
import { ConfirmDialog } from "../../shared/ui/ConfirmDialog";
import { Field, FormActions, FormAlert } from "../../shared/ui/FormFields";
import { useActionToast } from "../../shared/ui/Toast";
import { useUnsavedGuard } from "../../shared/ui/useUnsavedGuard";
import { useMoveScheduleTimeZone, useSchedules } from "../schedules";
import { useUpdateSettings } from "./api";
import { DefaultStatusesEditor } from "./DefaultStatusesEditor";
import { HolidaysEditor } from "./HolidaysEditor";
import { retentionError, settingsChanges, type SettingsValues, settingsValues } from "./settingsFormValues";
import type { OrgSettings } from "./types";
import { WorkingDaysField } from "./WorkingDaysField";

/** The org's settings: time zone (the org's date), first day of the week, working days, trash retention; then the
 * holidays and the statuses of new projects, each saved on its own (all share the settings' version). After a
 * conflict the latest settings are loaded and the user is told: there is no conflict dialog here. */
export function SettingsForm({ settings }: { settings: OrgSettings }) {
  const update = useUpdateSettings();
  const move = useMoveScheduleTimeZone();
  const { data: schedules = [] } = useSchedules();
  const { toast, fail } = useActionToast();
  const [values, setValues] = useState<SettingsValues>(() => settingsValues(settings));
  const [base, setBase] = useState(settings);
  const [error, setError] = useState("");
  /** After a zone change: the fixed schedules still in the old zone, offered to move. */
  const [offer, setOffer] = useState<{ from: string; to: string; count: number } | null>(null);
  const set = (patch: Partial<SettingsValues>) => setValues((current) => ({ ...current, ...patch }));
  const guard = useUnsavedGuard(JSON.stringify(values) !== JSON.stringify(settingsValues(base)));
  const invalidRetention = retentionError(values);

  function load(latest: OrgSettings) {
    setValues(settingsValues(latest));
    setBase(latest);
  }

  /** Takes the new version and the part a section saved, keeping what is being typed in the others. */
  const keep = (latest: OrgSettings, part: Partial<OrgSettings>) =>
    setBase((b) => ({ ...b, version: latest.version, updated_at: latest.updated_at, ...part }));

  async function onSubmit(event: FormEvent) {
    event.preventDefault();
    setError("");
    if (invalidRetention) {
      document.getElementById("retention")?.focus();
      return;
    }
    const data = settingsChanges(values, base);
    if (!data) return toast("Nothing changed");
    try {
      load(await update.mutateAsync({ version: base.version, data }));
      toast("Settings saved");
      if (data.timezone && data.timezone !== base.timezone) {
        const count = schedules.filter(
          (s) => s.rule.trigger === "fixed" && s.state !== "ended" && s.rule.timezone === base.timezone,
        ).length;
        if (count) setOffer({ from: base.timezone, to: data.timezone, count });
      }
    } catch (err) {
      const latest = versionConflict<OrgSettings>(err);
      if (latest) {
        load(latest);
        fail(err);
      } else if (adminOnly(err)) {
        fail(err);
      } else {
        setError(describeError(err));
      }
    }
  }

  async function moveSchedules() {
    if (!offer) return;
    try {
      const { changed } = await move.mutateAsync({ from: offer.from, to: offer.to });
      toast(`${plural(changed, "schedule")} moved to ${offer.to}`);
    } catch (err) {
      fail(err);
    }
    setOffer(null);
  }

  const browser = zoneToday(browserTimeZone());
  return (
    <>
      <form noValidate aria-label="Settings" onSubmit={(e) => void onSubmit(e)} className="card grid gap-5 px-4 py-5">
        <PanelHead padded icon="settings" title="Dates and trash" />
        <FormAlert message={error} />
        <Field
          id="timezone"
          label="Time zone"
          hint={
            <>
              Decides "today": when tasks become due and overdue, and the time zone of new schedules. Today there:{" "}
              {formatDay(dateIn(values.timezone))}.
            </>
          }
          showHint
        >
          <div className="flex gap-2">
            <TimeZoneField
              id="timezone"
              className="min-w-0 flex-1 md:max-w-[calc(50%-8px)]"
              value={values.timezone}
              onChange={(timezone) => set({ timezone })}
            />
            {browser !== zoneToday(values.timezone) && (
              <button type="button" className="btn shrink-0" onClick={() => set({ timezone: browser })}>
                Use {written(browser)}
              </button>
            )}
          </div>
        </Field>

        <Field id="week-start" label="First day of the week" hint="Order of the weekdays in the schedule editor.">
          <select
            id="week-start"
            className="input md:max-w-[calc(50%-8px)]"
            value={values.weekStart}
            onChange={(e) => set({ weekStart: Number(e.target.value) === 6 ? 6 : 0 })}
          >
            <option value={0}>Monday</option>
            <option value={6}>Sunday</option>
          </select>
        </Field>

        <WorkingDaysField
          value={values.workingDays}
          weekStart={values.weekStart}
          onChange={(workingDays) => set({ workingDays })}
        />

        <Field
          id="retention"
          label="Keep deleted items for"
          error={invalidRetention || undefined}
          hint={`${LIMITS.trashRetentionMin} to ${LIMITS.trashRetentionMax} days. A shorter time removes older items from the trash at once.`}
          // A warning to read before changing it, not once changing.
          showHint
        >
          <div className="flex items-center gap-2">
            <input
              id="retention"
              type="number"
              inputMode="numeric"
              min={LIMITS.trashRetentionMin}
              max={LIMITS.trashRetentionMax}
              className="input w-28"
              aria-invalid={!!invalidRetention}
              aria-describedby={invalidRetention ? "retention-error" : undefined}
              value={values.retention}
              onChange={(e) => set({ retention: e.target.value })}
            />
            <span className="text-[13px] text-fg-2">days</span>
          </div>
        </Field>

        <FormActions>
          <button type="submit" className="btn btn-primary" disabled={update.isPending}>
            {base.confirmed ? "Save settings" : "Save and confirm"}
          </button>
        </FormActions>
      </form>

      <HolidaysEditor
        settings={base}
        // After a conflict every field shows the latest values; after a save only the version and list changed.
        onLatest={(latest, conflict) => (conflict ? load(latest) : keep(latest, { holidays: latest.holidays }))}
      />

      <DefaultStatusesEditor
        settings={base}
        onSaved={(latest) => keep(latest, { default_statuses: latest.default_statuses })}
        onConflict={load}
      />

      {guard}

      <ConfirmDialog
        open={offer !== null}
        title="Move schedules too?"
        message={
          offer
            ? `${plural(offer.count, "schedule")} ${offer.count === 1 ? "runs" : "run"} at times in ${offer.from}. Move ${offer.count === 1 ? "it" : "them"} to ${offer.to}? Each keeps its time of day, now in the new zone; open runs keep their dates.`
            : ""
        }
        confirmText="Move schedules"
        danger={false}
        busy={move.isPending}
        onConfirm={() => void moveSchedules()}
        onCancel={() => setOffer(null)}
      />
    </>
  );
}
