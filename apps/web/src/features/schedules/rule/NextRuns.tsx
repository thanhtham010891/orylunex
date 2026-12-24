import { blockingError } from "../../../shared/api/refresh";
import { describeError } from "../../../shared/api/errors";
import { formatDay } from "../../../shared/lib/format";
import { knownTimeZone } from "../../../shared/lib/orgDate";
import { useRulePreview } from "../api";
import type { Rule, RunPreview } from "../types";
import { ruleError } from "./ruleError";

function previewLabel(run: RunPreview, zone: string | undefined): string {
  if (!run.at || !zone) return formatDay(run.due);
  return new Date(run.at).toLocaleString(undefined, {
    timeZone: knownTimeZone(zone),
    weekday: "short",
    month: "short",
    day: "numeric",
    hour: "2-digit",
    minute: "2-digit",
  });
}

/** The next runs of the rule, computed by the server with the scheduler's own code (no date logic here). For a saved
 * schedule (`scheduleId`), they go on after the runs it has. */
export function NextRuns({ rule, scheduleId }: { rule: Rule; scheduleId?: number }) {
  const { data, error, isFetching } = useRulePreview(ruleError(rule) ? null : rule, 5, scheduleId);
  if (blockingError(error, data)) return <p className="hint text-danger">{describeError(error)}</p>;
  if (!data) return null;
  return (
    <div aria-live="polite" className={isFetching ? "opacity-60" : ""}>
      <p className="text-xs font-medium text-fg-2">Next runs</p>
      {data.length ? (
        <ul aria-label="Next runs" className="mt-1 flex flex-wrap gap-1.5">
          {data.map((run) => (
            <li key={run.due + (run.at ?? "")} className="chip">
              {previewLabel(run, rule.timezone)}
            </li>
          ))}
        </ul>
      ) : (
        <p className="hint">This rule has no more runs.</p>
      )}
      {rule.trigger === "after_completion" && data.length > 0 && (
        <p className="hint mt-1">Assuming each run is done on its due date.</p>
      )}
    </div>
  );
}
