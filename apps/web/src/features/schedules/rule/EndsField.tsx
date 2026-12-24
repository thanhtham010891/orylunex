import { LIMITS } from "../../../shared/api/limits";
import type { Rule } from "../types";
import { clamp } from "./clamp";

type Ends = "never" | "until" | "max_runs";

/** When the rule stops: never, on a date, or after a number of runs. */
export function EndsField({ value, onChange }: { value: Rule; onChange: (rule: Rule) => void }) {
  const ends: Ends = value.until !== null ? "until" : value.max_runs !== null ? "max_runs" : "never";
  const set = (patch: Partial<Pick<Rule, "until" | "max_runs">>) => onChange({ ...value, ...patch });
  return (
    <div className="flex flex-col gap-1.5">
      <span className="text-xs font-medium text-fg-2" id="rule-ends">
        Ends
      </span>
      <div className="flex gap-2">
        <select
          className="input"
          aria-labelledby="rule-ends"
          value={ends}
          onChange={(e) => {
            // The options are the three Ends values.
            const next = e.target.value as Ends;
            set({
              until: next === "until" ? (value.until ?? value.starts_on) : null,
              max_runs: next === "max_runs" ? (value.max_runs ?? 5) : null,
            });
          }}
        >
          <option value="never">Never</option>
          <option value="until">On date</option>
          <option value="max_runs">After</option>
        </select>
        {ends === "until" && (
          <input
            type="date"
            className="input"
            aria-label="Last date"
            min="2000-01-01"
            max="2100-12-31"
            value={value.until ?? ""}
            onChange={(e) => set({ until: e.target.value })}
          />
        )}
        {ends === "max_runs" && (
          <label className="flex items-center gap-2 text-[13px] text-fg-2">
            <input
              type="number"
              className="input w-20"
              aria-label="Number of runs"
              min={1}
              max={LIMITS.ruleMaxRuns}
              value={value.max_runs ?? 1}
              onChange={(e) => set({ max_runs: clamp(e.target.value, LIMITS.ruleMaxRuns) })}
            />
            runs
          </label>
        )}
      </div>
    </div>
  );
}
