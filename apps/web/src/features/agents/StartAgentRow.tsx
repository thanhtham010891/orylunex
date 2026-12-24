import { type StartChoice, workingRoles } from "./startDefaults";
import { type Agent, type Does, roleLabel } from "./types";

const DOES: { value: Does; label: string }[] = [
  { value: "plan", label: "Plans" },
  { value: "develop", label: "Develops" },
  { value: "review", label: "Reviews and merges" },
  { value: "test", label: "Tests" },
];

/** One agent of Start orbit: checked to be in the file, with its model and what it does there. */
export function StartAgentRow({
  agent,
  choice,
  others,
  does,
  onChange,
}: {
  agent: Agent;
  choice: StartChoice;
  /** The codes of its other projects. */
  others: string[];
  does: Does;
  onChange: (choice: StartChoice) => void;
}) {
  const id = `start-${agent.id}`;
  return (
    <li className="rounded-lg border border-line p-3" aria-labelledby={`${id}-name`}>
      <label className="flex items-center gap-2 font-semibold">
        <input
          type="checkbox"
          checked={choice.checked}
          onChange={(e) => onChange({ ...choice, checked: e.target.checked })}
        />
        <span id={`${id}-name`}>{agent.name}</span>
        <span className="text-xs font-normal text-muted">{workingRoles(agent).map(roleLabel).join(", ")}</span>
      </label>
      {others.length > 0 && (
        <p className="hint mt-1">
          {agent.name} also works in {others.join(", ")}: its new token stops the orbit files there.
        </p>
      )}
      {choice.checked && (
        <div className="mt-3 grid gap-3 sm:grid-cols-2">
          <label className="flex flex-col gap-1.5">
            <span className="label">Model</span>
            <select
              className="input"
              value={choice.model}
              onChange={(e) => onChange({ ...choice, model: e.target.value === "opus" ? "opus" : "sonnet" })}
            >
              <option value="opus">opus</option>
              <option value="sonnet">sonnet</option>
            </select>
          </label>
          <label className="flex flex-col gap-1.5">
            <span className="label">Does</span>
            <select
              className="input"
              value={does}
              disabled={does === "plan"}
              onChange={(e) =>
                onChange({ ...choice, does: DOES.find((d) => d.value === e.target.value)?.value ?? null })
              }
            >
              {DOES.filter((d) => (d.value === "plan") === (does === "plan")).map((d) => (
                <option key={d.value} value={d.value}>
                  {d.label}
                </option>
              ))}
            </select>
          </label>
        </div>
      )}
    </li>
  );
}
