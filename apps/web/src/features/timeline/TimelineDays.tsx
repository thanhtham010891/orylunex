import { memo } from "react";
import { fromDayNumber } from "../../shared/lib/dates";
import { orgWeekStart } from "../../shared/lib/orgDate";
import { DAY, type Geometry } from "./chartParts";
import type { Timeline } from "./types";

type Props = { data: Timeline; geometry: Geometry; today: number };

const dayOffOf = (data: Timeline) => {
  const working = new Set(data.working_days);
  const holidays = new Set(data.holidays.map((h) => h.date));
  return (day: { iso: string; weekday: number }) => !working.has(day.weekday) || holidays.has(day.iso);
};

const daysOf = ({ first, days }: Geometry) =>
  Array.from({ length: days }, (_, i) => {
    const iso = fromDayNumber(first + i);
    const date = new Date(`${iso}T00:00:00Z`);
    // Weekday numbered like the API: 0 Monday … 6 Sunday.
    return {
      iso,
      number: first + i,
      day: date.getUTCDate(),
      weekday: (date.getUTCDay() + 6) % 7,
      month: iso.slice(0, 7),
    };
  });

const monthName = (iso: string) =>
  new Date(`${iso}T00:00:00Z`).toLocaleString(undefined, { month: "short", year: "numeric", timeZone: "UTC" });

/** Narrower days than this show weeks in the heading; narrower than WEEK_PX, months only, and no days off. */
const DAY_PX = DAY;
const WEEK_PX = 10;

/** The second row of the heading when days are too narrow for their numbers: one cell per week, from the org's
 * first day of the week, named by the date it starts. */
function Weeks({ geometry }: { geometry: Geometry }) {
  const weeks: { iso: string; day: number; start: number; span: number }[] = [];
  daysOf(geometry).forEach((d, i) => {
    const current = weeks.at(-1);
    if (current && d.weekday !== orgWeekStart()) current.span += 1;
    else weeks.push({ iso: d.iso, day: d.day, start: i, span: 1 });
  });
  return (
    <div className="relative h-8 border-b border-line">
      {weeks.map((w) => (
        <div
          key={w.iso}
          title={`Week of ${w.iso}`}
          className="absolute top-0 grid h-full place-items-center overflow-clip border-l border-line/40 text-[11px] text-fg-2 tabular-nums"
          style={{ left: w.start * geometry.day, width: w.span * geometry.day }}
        >
          {w.span >= 3 && w.day}
        </div>
      ))}
    </div>
  );
}

/** The calendar's heading: months, then days (or weeks when zoomed out). Memoized: it does not change while the
 * rows scroll. */
export const TimelineDays = memo(function TimelineDays({ data, geometry, today }: Props) {
  const px = geometry.day;
  const days = daysOf(geometry);
  const dayOff = dayOffOf(data);
  const holiday = new Map(data.holidays.map((h) => [h.date, h.name]));
  const months: { iso: string; month: string; start: number; span: number }[] = [];
  days.forEach((d, i) => {
    const current = months.at(-1);
    if (current?.month === d.month) current.span += 1;
    else months.push({ iso: d.iso, month: d.month, start: i, span: 1 });
  });
  return (
    <>
      <div className="relative h-6 border-b border-line/60">
        {months.map((m) => (
          <div
            key={m.month}
            className="absolute top-0 overflow-clip border-l border-line/60 text-[11px] leading-6 font-semibold text-fg-2"
            style={{ left: m.start * px, width: m.span * px }}
          >
            {/* The name stays in view while the days of its month scroll past. */}
            <span className="sticky left-0 inline-block px-2 whitespace-nowrap">{monthName(m.iso)}</span>
          </div>
        ))}
      </div>
      {px < DAY_PX ? (
        px >= WEEK_PX ? (
          <Weeks geometry={geometry} />
        ) : (
          <div className="h-8 border-b border-line" />
        )
      ) : (
        <div className="flex h-8 border-b border-line">
          {days.map((d) => (
            <div
              key={d.iso}
              className={`grid shrink-0 place-items-center text-[11px] tabular-nums ${
                d.number === today ? "font-bold text-primary" : dayOff(d) ? "text-muted" : "text-fg-2"
              }`}
              style={{ width: px }}
              title={holiday.get(d.iso)}
            >
              {d.day}
            </div>
          ))}
        </div>
      )}
    </>
  );
});

/** Behind the bars: the days off, and today. Memoized: it does not change while the rows scroll. */
export const TimelineBackdrop = memo(function TimelineBackdrop({ data, geometry, today }: Props) {
  const dayOff = dayOffOf(data);
  const { first, days, day: px } = geometry;
  return (
    <>
      {/* A few pixels a day, the days off would only stripe the chart. */}
      {px >= WEEK_PX &&
        daysOf(geometry).map((d, i) =>
          dayOff(d) ? (
            <div
              key={d.iso}
              aria-hidden="true"
              className="absolute inset-y-0 bg-surface-2/70"
              style={{ left: i * px, width: px }}
            />
          ) : null,
        )}
      {today >= first && today < first + days && (
        <div
          aria-hidden="true"
          title="Today"
          className="absolute inset-y-0 z-[2] w-0.5 bg-primary/70"
          style={{ left: (today - first) * px + px / 2 - 1 }}
        />
      )}
    </>
  );
});
