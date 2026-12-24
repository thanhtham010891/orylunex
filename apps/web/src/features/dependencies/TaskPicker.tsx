import { useEffect, useId, useState } from "react";
import { Icon } from "../../shared/ui/Icon";
import { isDone, type Task, useTasks } from "../tasks";

/** Search box that lists matching tasks to pick from. */
export function TaskPicker({
  exclude,
  busy,
  error,
  onPick,
  onClose,
}: {
  exclude: Set<number>;
  busy: boolean;
  error: string;
  onPick: (task: Task) => void;
  onClose: () => void;
}) {
  const [text, setText] = useState("");
  const [q, setQ] = useState("");
  const listId = useId();

  useEffect(() => {
    const timer = setTimeout(() => setQ(text.trim()), 200);
    return () => clearTimeout(timer);
  }, [text]);

  const { data, isFetching } = useTasks({ q: q || undefined, sort: "updated_at", order: "desc", limit: 20 });
  const options = (data?.items ?? []).filter((t) => !exclude.has(t.id)).slice(0, 8);

  return (
    <div className="mt-1 rounded-lg border border-line bg-surface-2/50 p-2">
      <div className="relative">
        <Icon
          name="search"
          className="pointer-events-none absolute top-1/2 left-2.5 size-4 -translate-y-1/2 text-muted"
        />
        <input
          autoFocus
          type="search"
          className="input pl-8"
          placeholder="Search tasks to add as a blocker…"
          aria-label="Search blocking task"
          aria-controls={listId}
          aria-invalid={!!error}
          maxLength={100}
          value={text}
          onChange={(e) => setText(e.target.value)}
          onKeyDown={(e) => {
            if (e.key === "Escape") onClose();
          }}
        />
      </div>
      {error && (
        <p role="alert" className="field-error mt-1.5 px-1">
          {error}
        </p>
      )}
      <ul id={listId} aria-label="Matching tasks" aria-busy={isFetching} className="mt-1.5 flex flex-col">
        {options.map((t) => (
          <li key={t.id}>
            <button
              type="button"
              disabled={busy}
              onClick={() => onPick(t)}
              className="flex w-full cursor-pointer items-center gap-2 rounded-md px-2 py-1.5 text-left text-[13px] hover:bg-surface-3 disabled:opacity-60"
            >
              <Icon
                name={isDone(t) ? "checkCircle" : "circle"}
                className={`size-3.5 ${isDone(t) ? "text-success" : "text-muted"}`}
              />
              <span className="flex-1 truncate">{t.title}</span>
              <span className="text-xs text-muted tabular-nums">#{t.id}</span>
            </button>
          </li>
        ))}
        {!isFetching && options.length === 0 && (
          <li className="px-2 py-1.5 text-[13px] text-muted">No matching tasks.</li>
        )}
      </ul>
      <div className="mt-1 flex justify-end">
        <button type="button" className="btn btn-ghost btn-sm" onClick={onClose}>
          Cancel
        </button>
      </div>
    </div>
  );
}
