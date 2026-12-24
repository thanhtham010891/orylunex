import type { Rule } from "../types";

/** Client-side checks that mirror the API, so the form can point at the field. */
export function ruleError(rule: Rule): string | undefined {
  if (!rule.starts_on) return "Choose the date of the first run.";
  if (rule.until !== null && !rule.until) return "Choose the last date, or pick another end.";
  if (rule.until && rule.until < rule.starts_on) return "The last date must be on or after the first run.";
  if (rule.trigger === "fixed" && !rule.timezone) return "Choose a time zone.";
  if (rule.kind === "cron" && rule.expr.trim().split(/\s+/).length !== 5)
    return "Enter a cron expression of five fields: minute hour day month weekday.";
  return undefined;
}
