import { timeZoneOptions } from "../../../shared/lib/orgDate";
import type { PatternRule, Rule } from "../types";

type Props = { value: Rule; onChange: (rule: Rule) => void };

/** The parts of a fixed-schedule rule: time of day (not for cron), time zone, and what to do with missed runs. */
export function FixedTriggerFields({ value, onChange }: Props) {
  const zones = timeZoneOptions(value.timezone);
  return (
    <>
      {value.kind !== "cron" && (
        <div className="flex flex-col gap-1.5">
          <span className="text-xs font-medium text-fg-2" id="rule-time">
            Time
          </span>
          <div className="flex items-center gap-2">
            <select
              className="input w-auto min-w-0"
              aria-labelledby="rule-time"
              value={value.time ? "time" : "day"}
              onChange={(e) => onChange({ ...value, time: e.target.value === "time" ? "09:00" : null })}
            >
              <option value="day">Any time that day</option>
              <option value="time">At</option>
            </select>
            {value.time && (
              <input
                type="time"
                className="input w-32"
                aria-label="Time of day"
                required
                value={value.time}
                onChange={(e) => onChange({ ...value, time: e.target.value || "00:00" })}
              />
            )}
          </div>
        </div>
      )}
      <label className="flex flex-col gap-1.5">
        <span className="text-xs font-medium text-fg-2">Time zone</span>
        <select
          className="input"
          value={value.timezone}
          onChange={(e) => onChange({ ...value, timezone: e.target.value })}
        >
          {zones.map((zone) => (
            <option key={zone} value={zone}>
              {zone.replace(/_/g, " ")}
            </option>
          ))}
        </select>
      </label>
      <div className="flex flex-col gap-1.5 sm:col-span-2">
        <span className="text-xs font-medium text-fg-2" id="rule-missed">
          If a run is not done by the time the next one comes
        </span>
        <div role="radiogroup" aria-labelledby="rule-missed" className="flex flex-wrap gap-4 text-[13px]">
          {(
            [
              ["skip", "Mark it missed"],
              ["stack", "Keep it open"],
            ] as const
          ).map(([missed, label]) => (
            <label key={missed} className="flex cursor-pointer items-center gap-2">
              <input
                type="radio"
                name="missed"
                checked={value.missed === missed}
                onChange={() => onChange({ ...value, missed })}
              />
              {label}
            </label>
          ))}
        </div>
      </div>
    </>
  );
}

/** The part of an after-completion rule (always a pattern): what the next run is counted from. */
export function CompletionTriggerFields({ value, onChange }: { value: PatternRule; onChange: (rule: Rule) => void }) {
  return (
    <label className="flex flex-col gap-1.5">
      <span className="text-xs font-medium text-fg-2">Next run counted from</span>
      <select
        className="input"
        value={value.basis ?? "due"}
        onChange={(e) => {
          // The two options below.
          const basis = e.target.value as "due" | "completion";
          onChange({ ...value, basis, weekdays: basis === "completion" ? [] : value.weekdays });
        }}
      >
        <option value="due">The run's due date</option>
        <option value="completion">The day it is done</option>
      </select>
    </label>
  );
}
