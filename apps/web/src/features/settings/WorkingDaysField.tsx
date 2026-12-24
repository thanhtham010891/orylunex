import { WEEKDAYS } from "../schedules";

const MON_FRI = [0, 1, 2, 3, 4];
const EVERY_DAY = [0, 1, 2, 3, 4, 5, 6];

/** Toggles for the weekdays the org works (at least one), in the order of the org's week, with two shortcuts. */
export function WorkingDaysField({
  value,
  weekStart,
  onChange,
}: {
  value: number[];
  weekStart: 0 | 6;
  onChange: (days: number[]) => void;
}) {
  const order = Array.from({ length: 7 }, (_, i) => (weekStart + i) % 7);
  const same = (days: number[]) => days.join() === value.join();
  return (
    <fieldset className="flex flex-col gap-1.5">
      <legend className="label mb-1.5">Working days</legend>
      <div className="flex flex-wrap items-center gap-1">
        <div role="group" aria-label="Working days" className="flex flex-wrap gap-1">
          {order.map((day) => {
            const on = value.includes(day);
            return (
              <button
                key={day}
                type="button"
                aria-pressed={on}
                // The last working day cannot be turned off.
                disabled={on && value.length === 1}
                title={on && value.length === 1 ? "At least one working day" : undefined}
                onClick={() => onChange(on ? value.filter((d) => d !== day) : [...value, day].sort((a, b) => a - b))}
                className="h-8 w-11 cursor-pointer rounded-md border border-line bg-surface text-xs font-medium text-fg-2 hover:border-line-strong disabled:cursor-not-allowed aria-pressed:border-primary aria-pressed:bg-primary-soft aria-pressed:text-primary"
              >
                {WEEKDAYS[day]}
              </button>
            );
          })}
        </div>
        <button
          type="button"
          className="btn btn-ghost h-8 text-xs"
          disabled={same(MON_FRI)}
          onClick={() => onChange(MON_FRI)}
        >
          Monday to Friday
        </button>
        <button
          type="button"
          className="btn btn-ghost h-8 text-xs"
          disabled={same(EVERY_DAY)}
          onClick={() => onChange(EVERY_DAY)}
        >
          Every day
        </button>
      </div>
      <span className="hint">The timeline's critical path counts only these days; the others are shaded.</span>
    </fieldset>
  );
}
