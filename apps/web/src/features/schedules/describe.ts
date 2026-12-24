import { formatDay } from "../../shared/lib/format";
import { knownTimeZone, orgTimeZone, orgTodayIso } from "../../shared/lib/orgDate";
import type { CronRule, Frequency, PatternRule, Rule, RuleKind, ScheduleState, Trigger } from "./types";

export const WEEKDAYS = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"] as const;
const UNIT: Record<Frequency, string> = { daily: "day", weekly: "week", monthly: "month", yearly: "year" };

export const STATE_LABEL: Record<ScheduleState, string> = { active: "Active", paused: "Paused", ended: "Ended" };

/** The cron syntax the server accepts, as a hint for the form. */
export const CRON_HINT = "minute hour day month weekday, e.g. 0 9 * * mon-fri; runs at least 15 minutes apart";

/** e.g. "Every 2 weeks on Mon, Thu at 08:00 (Asia/Ho_Chi_Minh) · until Mar 1, 2027", or "Cron 0 9 * * mon-fri". */
export function describeRule(rule: Rule): string {
  let text: string;
  if (rule.kind === "cron") {
    text = `Cron ${rule.expr}`;
  } else {
    const unit = UNIT[rule.frequency];
    text = rule.interval === 1 ? `Every ${unit}` : `Every ${rule.interval} ${unit}s`;
    if (rule.weekdays.length) text += ` on ${rule.weekdays.map((d) => WEEKDAYS[d]).join(", ")}`;
    if (rule.trigger === "fixed" && rule.time) text += ` at ${rule.time}`;
  }
  if (rule.trigger === "fixed" && rule.timezone && rule.timezone !== orgTimeZone()) text += ` (${rule.timezone})`;
  if (rule.trigger === "after_completion")
    text +=
      rule.basis === "completion" ? ", counted from the day the last one is done" : ", after the last one is done";
  if (rule.until) text += ` · until ${formatDay(rule.until)}`;
  if (rule.max_runs) text += ` · ${rule.max_runs} run${rule.max_runs === 1 ? "" : "s"}`;
  return text;
}

/** Today as YYYY-MM-DD: the org's date. */
export const todayIso = orgTodayIso;

/** When the next run of a schedule comes: the scheduler's next time (fixed), else the open run's due date. */
export function nextRunLabel(schedule: {
  next_run_at: string | null;
  next_due: string | null;
  rule: Rule;
}): string | null {
  if (schedule.next_run_at) {
    return new Date(schedule.next_run_at).toLocaleString(undefined, {
      timeZone: knownTimeZone(schedule.rule.timezone),
      weekday: "short",
      month: "short",
      day: "numeric",
      ...(hasTime(schedule.rule) ? { hour: "2-digit", minute: "2-digit" } : {}),
    });
  }
  return schedule.next_due ? formatDay(schedule.next_due) : null;
}

/** Whether the runs of a rule have a time of day (a cron rule always has one). */
export function hasTime(rule: Rule): boolean {
  return rule.kind === "cron" || Boolean(rule.time);
}

const PATTERN_DEFAULTS = { kind: "rule", frequency: "weekly", interval: 1 } as const;

/** A cron rule as a weekly pattern at 09:00; a pattern rule as it is. */
function asPattern(rule: Rule): PatternRule {
  if (rule.kind === "rule") return rule;
  const { expr: _expr, ...common } = rule;
  return { ...common, ...PATTERN_DEFAULTS, weekdays: [], time: "09:00" };
}

/** A pattern rule as a daily cron expression at its time (09:00 without one); a cron rule as it is. */
function asCron(rule: Rule): CronRule {
  if (rule.kind === "cron") return rule;
  const { frequency: _frequency, interval: _interval, weekdays: _weekdays, time, ...common } = rule;
  const [hour, minute] = (time ?? "09:00").split(":").map(Number);
  return { ...common, trigger: "fixed", kind: "cron", expr: `${minute} ${hour} * * *` };
}

/** The same rule with the fields of another trigger (the fields of the old one are dropped). A cron rule
 * becomes a pattern rule when it leaves the fixed trigger. */
export function withTrigger(rule: Rule, trigger: Trigger): Rule {
  // A new fixed rule starts in the org's zone; it keeps its own zone afterwards.
  const timezone = rule.timezone ?? orgTimeZone();
  const missed = rule.missed ?? "skip";
  if (trigger === "fixed" && rule.kind === "cron") return { ...rule, timezone, missed };
  const { basis: _basis, timezone: _timezone, missed: _missed, time, ...common } = asPattern(rule);
  return trigger === "fixed"
    ? { ...common, trigger, time: time ?? "09:00", timezone, missed }
    : { ...common, trigger, basis: rule.basis ?? "due" };
}

/** The same fixed rule as a pattern or as a cron expression. */
export function withKind(rule: Rule, kind: RuleKind): Rule {
  return kind === "cron" ? asCron(rule) : asPattern(rule);
}

export function defaultRule(): Rule {
  return withTrigger(
    {
      trigger: "fixed",
      ...PATTERN_DEFAULTS,
      weekdays: [],
      starts_on: todayIso(),
      until: null,
      max_runs: null,
      span_days: 0,
    },
    "fixed",
  );
}
