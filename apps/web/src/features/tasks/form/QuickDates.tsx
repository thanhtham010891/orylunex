import { quickDates } from "../../../shared/lib/dates";
import { formatDay } from "../../../shared/lib/format";
import { orgTodayIso, orgWeekStart } from "../../../shared/lib/orgDate";

/** Dates set with one click beside a date field: today, tomorrow, next week. */
export function QuickDates({ what, onPick }: { what: string; onPick: (date: string) => void }) {
  return (
    <div role="group" aria-label={`${what}: quick dates`} className="flex flex-wrap gap-1.5">
      {quickDates(orgTodayIso(), orgWeekStart()).map(({ label, date }) => (
        <button
          key={label}
          type="button"
          className="chip cursor-pointer text-fg-2 hover:border-primary/40 hover:text-primary"
          aria-label={`${what} ${label.toLowerCase()}, ${formatDay(date)}`}
          title={formatDay(date)}
          onClick={() => onPick(date)}
        >
          {label}
        </button>
      ))}
    </div>
  );
}
