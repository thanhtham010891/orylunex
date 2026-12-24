import { Link } from "react-router";
import { LIMITS } from "../../../shared/api/limits";
import { orgWeekStart, orgWorkingDays } from "../../../shared/lib/orgDate";
import { WEEKDAYS } from "../describe";
import type { Frequency, PatternRule } from "../types";
import { clamp } from "./clamp";

const UNITS: Record<Frequency, [string, string]> = {
  daily: ["day", "days"],
  weekly: ["week", "weeks"],
  monthly: ["month", "months"],
  yearly: ["year", "years"],
};

/** Weekday numbers (0 = Monday) in the order of the org's week: Monday first, or Sunday first. */
function weekOrder(): number[] {
  const start = orgWeekStart();
  return Array.from({ length: 7 }, (_, i) => (start + i) % 7);
}

/**
 * Fills in "every week on the org's working days". The days are copied into the rule: changing them in the settings
 * later leaves saved schedules alone.
 */
function WorkingDaysShortcut({ value, onPick }: { value: PatternRule; onPick: (patch: Partial<PatternRule>) => void }) {
  const days = orgWorkingDays();
  // "Every day" is already an option of its own.
  if (days.length === 7)
    return (
      <Link to="/settings" className="text-xs text-muted hover:underline">
        Working days are set in Settings
      </Link>
    );
  const on = value.frequency === "weekly" && value.interval === 1 && value.weekdays.join() === days.join();
  return (
    <button
      type="button"
      className="btn btn-ghost h-8 text-xs"
      disabled={on}
      onClick={() => onPick({ frequency: "weekly", interval: 1, weekdays: days })}
    >
      Every working day
    </button>
  );
}

/** Every N units, and the weekdays of a weekly rule. */
export function PatternFields({ value, onChange }: { value: PatternRule; onChange: (rule: PatternRule) => void }) {
  const set = (patch: Partial<PatternRule>) => onChange({ ...value, ...patch });
  return (
    <>
      <div className="flex flex-wrap items-center gap-2 text-[13px] text-fg-2">
        <span>Every</span>
        <input
          type="number"
          className="input w-20"
          aria-label="Interval"
          min={1}
          max={LIMITS.ruleInterval}
          value={value.interval}
          onChange={(e) => set({ interval: clamp(e.target.value, LIMITS.ruleInterval) })}
        />
        <select
          id="frequency"
          className="input w-auto"
          aria-label="Frequency"
          value={value.frequency}
          onChange={(e) => {
            // The options are the keys of UNITS.
            const frequency = e.target.value as Frequency;
            set({ frequency, weekdays: frequency === "weekly" ? value.weekdays : [] });
          }}
        >
          {/* Object.keys of a Record keyed by a union gives exactly that union. */}
          {(Object.keys(UNITS) as Frequency[]).map((f) => (
            <option key={f} value={f}>
              {UNITS[f][value.interval === 1 ? 0 : 1]}
            </option>
          ))}
        </select>
        {/* Counted from the day it is done, a rule has no weekdays. */}
        {value.basis !== "completion" && <WorkingDaysShortcut value={value} onPick={set} />}
      </div>

      {value.frequency === "weekly" && value.basis !== "completion" && (
        <div role="group" aria-label="On weekdays" className="flex flex-wrap gap-1">
          {weekOrder().map((day) => {
            const name = WEEKDAYS[day];
            if (!name) return null;
            const on = value.weekdays.includes(day);
            return (
              <button
                key={name}
                type="button"
                aria-pressed={on}
                onClick={() =>
                  set({ weekdays: on ? value.weekdays.filter((d) => d !== day) : [...value.weekdays, day].sort() })
                }
                className="h-8 w-11 cursor-pointer rounded-md border border-line bg-surface text-xs font-medium text-fg-2 hover:border-line-strong aria-pressed:border-primary aria-pressed:bg-primary-soft aria-pressed:text-primary"
              >
                {name}
              </button>
            );
          })}
        </div>
      )}
    </>
  );
}
