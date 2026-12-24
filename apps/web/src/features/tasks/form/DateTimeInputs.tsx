import type { KeyboardEvent } from "react";
import { QuickDates } from "./QuickDates";

/** A date and its optional time of day, on two lines where they do not fit on one. The time can only be set once there
 * is a date. Below them, the dates set with one click. */
export function DateTimeInputs({
  id,
  what,
  date,
  time,
  invalid,
  onDate,
  onTime,
  autoFocus,
  onEscape,
}: {
  id: string;
  what: string;
  date: string;
  time: string;
  invalid: boolean;
  onDate: (value: string) => void;
  onTime: (value: string) => void;
  autoFocus?: boolean;
  onEscape?: () => void;
}) {
  const onKeyDown = onEscape && ((e: KeyboardEvent) => e.key === "Escape" && onEscape());
  return (
    <div className="flex flex-col gap-2">
      <div className="flex flex-wrap gap-2">
        <input
          id={id}
          type="date"
          autoFocus={autoFocus}
          className="input min-w-0 grow basis-32"
          min="2000-01-01"
          max="2100-12-31"
          aria-invalid={invalid}
          aria-describedby={invalid ? `${id}-error` : undefined}
          value={date}
          onChange={(e) => onDate(e.target.value)}
          onKeyDown={onKeyDown}
        />
        <input
          id={`${id}-time`}
          type="time"
          step={60}
          className="input w-[120px] shrink-0 disabled:opacity-50"
          aria-label={`${what} time (optional)`}
          title={date ? "Optional time of day" : "Pick a date first"}
          disabled={!date}
          value={date ? time : ""}
          onChange={(e) => onTime(e.target.value)}
          onKeyDown={onKeyDown}
        />
      </div>
      <QuickDates what={what} onPick={onDate} />
    </div>
  );
}
