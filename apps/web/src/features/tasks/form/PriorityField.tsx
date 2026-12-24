import { PRIORITY_LABEL } from "../format";
import type { Priority } from "../types";

export function PriorityField({ value, onChange }: { value: Priority; onChange: (priority: Priority) => void }) {
  return (
    <div className="flex flex-col gap-1.5">
      <span id="priority-label" className="label">
        Priority
      </span>
      <div role="radiogroup" aria-labelledby="priority-label" className="grid grid-cols-3 gap-2">
        {(["low", "medium", "high"] as const).map((p) => (
          <label
            key={p}
            className="flex h-9 cursor-pointer items-center justify-center rounded-lg border border-line bg-surface text-[13px] font-medium shadow-xs hover:border-line-strong has-checked:border-primary has-checked:bg-primary-soft has-checked:text-primary has-focus-visible:outline-2 has-focus-visible:outline-primary"
          >
            <input
              type="radio"
              name="priority"
              value={p}
              checked={value === p}
              onChange={() => onChange(p)}
              className="sr-only"
            />
            {PRIORITY_LABEL[p]}
          </label>
        ))}
      </div>
    </div>
  );
}
