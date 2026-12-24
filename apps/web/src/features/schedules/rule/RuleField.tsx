import { LIMITS } from "../../../shared/api/limits";
import { CRON_HINT, describeRule, withKind, withTrigger } from "../describe";
import type { Rule, RuleKind, Trigger } from "../types";
import { clamp } from "./clamp";
import { EndsField } from "./EndsField";
import { NextRuns } from "./NextRuns";
import { PatternFields } from "./PatternFields";
import { CompletionTriggerFields, FixedTriggerFields } from "./TriggerFields";

/** Editor of a schedule's rule: how often, from when, until when. */
export function RuleField({
  value,
  onChange,
  error,
  scheduleId,
}: {
  value: Rule;
  onChange: (rule: Rule) => void;
  error?: string;
  /** The schedule being edited, if saved: the next runs shown go on after its runs. */
  scheduleId?: number;
}) {
  const set = (patch: Partial<Pick<Rule, "starts_on" | "span_days">>) => onChange({ ...value, ...patch });
  const fixed = value.trigger === "fixed";

  return (
    <fieldset
      // A fieldset is by default never narrower than its content: on a phone it pushed the form off the screen.
      className="flex min-w-0 flex-col gap-4 rounded-lg border border-line p-4"
      aria-describedby={error ? "rule-error" : "rule-hint"}
    >
      <legend className="label px-1">When</legend>

      <div role="radiogroup" aria-label="Create the next run" className="flex flex-col gap-1.5 text-[13px] text-fg">
        {(
          [
            ["fixed", "On a fixed schedule", "Runs are created on their date and time, done or not."],
            [
              "after_completion",
              "After the current one is done",
              "The next run is created when the current one is done or skipped.",
            ],
          ] as [Trigger, string, string][]
        ).map(([trigger, label, hint]) => (
          <label key={trigger} className="flex cursor-pointer items-start gap-2">
            <input
              type="radio"
              name="trigger"
              className="mt-0.5"
              checked={value.trigger === trigger}
              onChange={() => onChange(withTrigger(value, trigger))}
            />
            <span>
              {label}
              <span className="block text-xs text-muted">{hint}</span>
            </span>
          </label>
        ))}
      </div>

      {fixed && (
        <div role="radiogroup" aria-label="Repeat as" className="flex flex-wrap gap-4 text-[13px] text-fg">
          {(
            [
              ["rule", "A repeating pattern"],
              ["cron", "A cron expression"],
            ] as [RuleKind, string][]
          ).map(([kind, label]) => (
            <label key={kind} className="flex cursor-pointer items-center gap-2">
              <input
                type="radio"
                name="kind"
                checked={value.kind === kind}
                onChange={() => onChange(withKind(value, kind))}
              />
              {label}
            </label>
          ))}
        </div>
      )}

      {value.kind === "cron" ? (
        <label className="flex flex-col gap-1.5">
          <span className="text-xs font-medium text-fg-2">Cron expression</span>
          <input
            className="input font-mono"
            aria-describedby="cron-hint"
            maxLength={LIMITS.ruleCron}
            required
            spellCheck={false}
            autoComplete="off"
            value={value.expr}
            onChange={(e) => onChange({ ...value, expr: e.target.value })}
          />
          <span id="cron-hint" className="hint">
            {CRON_HINT}, in the time zone below.
          </span>
        </label>
      ) : (
        <PatternFields value={value} onChange={onChange} />
      )}

      <div className="grid grid-cols-1 gap-3 sm:grid-cols-2">
        <label className="flex flex-col gap-1.5">
          <span className="text-xs font-medium text-fg-2">First run on or after</span>
          <input
            id="starts_on"
            type="date"
            className="input"
            min="2000-01-01"
            max="2100-12-31"
            required
            value={value.starts_on}
            onChange={(e) => set({ starts_on: e.target.value })}
          />
        </label>
        {fixed ? (
          <FixedTriggerFields value={value} onChange={onChange} />
        ) : (
          <CompletionTriggerFields value={value} onChange={onChange} />
        )}
        <EndsField value={value} onChange={onChange} />
        <label className="flex flex-col gap-1.5">
          <span className="text-xs font-medium text-fg-2">Starts before its due date</span>
          <span className="flex items-center gap-2 text-[13px] text-fg-2">
            <input
              type="number"
              className="input w-20"
              aria-label="Days before the due date"
              min={0}
              max={LIMITS.ruleSpanDays}
              value={value.span_days}
              onChange={(e) => set({ span_days: clamp(e.target.value, LIMITS.ruleSpanDays, 0) })}
            />
            days
          </span>
        </label>
      </div>

      {error ? (
        <p id="rule-error" className="field-error">
          {error}
        </p>
      ) : (
        <p id="rule-hint" className="hint">
          {describeRule(value)}.
        </p>
      )}
      <NextRuns rule={value} scheduleId={scheduleId} />
    </fieldset>
  );
}
