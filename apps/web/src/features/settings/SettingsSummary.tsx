import { PanelHead } from "../../shared/ui/PanelHead";
import type { ReactNode } from "react";
import { formatDay, parseDay, plural } from "../../shared/lib/format";
import { dateIn } from "../../shared/lib/orgDate";
import { CATEGORIES, PROJECT_COLORS, type ProjectColor } from "../projects";
import { WEEKDAYS } from "../schedules";
import type { Holiday, OrgSettings } from "./types";

/** A yearly holiday shows its day without a year: "Jan 1, every year". */
const holidayDay = ({ date, yearly }: Holiday) =>
  yearly
    ? `${parseDay(date).toLocaleDateString(undefined, { month: "short", day: "numeric" })}, every year`
    : formatDay(date);

function Row({ name, children }: { name: string; children: ReactNode }) {
  return (
    <div className="grid gap-1 px-4 py-4 sm:grid-cols-[12rem_minmax(0,1fr)] sm:gap-4">
      <dt className="text-[13px] font-medium text-fg-2">{name}</dt>
      <dd className="min-w-0 text-sm break-words">{children}</dd>
    </div>
  );
}

/** The org's settings, to read: for a member, whom the server lets change none of them. */
export function SettingsSummary({ settings }: { settings: OrgSettings }) {
  const { timezone, week_start: weekStart, working_days: working, holidays } = settings;
  const week = Array.from({ length: 7 }, (_, i) => (weekStart + i) % 7);
  const statuses = CATEGORIES.flatMap((c) => settings.default_statuses.filter((s) => s.category === c));
  return (
    <>
      <p className="mb-4 text-[13px] text-fg-2">Only an admin changes these settings.</p>
      <div className="card">
        <PanelHead icon="settings" title="Organization" />
        <dl aria-label="Settings" className="divide-y divide-line">
          <Row name="Time zone">
            {timezone}
            <span className="block text-[13px] text-muted">Today there: {formatDay(dateIn(timezone))}</span>
          </Row>
          <Row name="First day of the week">{weekStart === 6 ? "Sunday" : "Monday"}</Row>
          <Row name="Working days">
            {week
              .filter((day) => working.includes(day))
              .map((day) => WEEKDAYS[day])
              .join(", ")}
          </Row>
          <Row name="Keep deleted items for">{plural(settings.trash_retention_days, "day")}</Row>
          <Row name="Holidays">
            {holidays.length === 0 ? (
              <span className="text-muted">None</span>
            ) : (
              <ul className="flex flex-col gap-1">
                {holidays.map((holiday) => (
                  <li key={holiday.date}>
                    {holiday.name} <span className="text-muted">· {holidayDay(holiday)}</span>
                  </li>
                ))}
              </ul>
            )}
          </Row>
          <Row name="Statuses of new projects">
            <ul className="flex flex-wrap gap-1.5">
              {statuses.map(({ name, color }) => (
                <li key={name} className="chip text-fg">
                  <span
                    aria-hidden="true"
                    className="size-2 shrink-0 rounded-full"
                    // The server keeps only project colors.
                    style={{ background: PROJECT_COLORS[color as ProjectColor] }}
                  />
                  {name}
                </li>
              ))}
            </ul>
          </Row>
        </dl>
      </div>
    </>
  );
}
