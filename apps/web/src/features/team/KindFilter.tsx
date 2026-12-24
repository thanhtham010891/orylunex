import { ACTIVITY_KINDS, type ActivityKind } from "../history";

const LABEL: Record<ActivityKind | "all", string> = {
  all: "All",
  comments: "Comments",
  status: "Status",
  assigned: "Assigned",
};

const TITLE: Record<ActivityKind | "all", string> = {
  all: "Everything that happened",
  comments: "Comments, questions and answers",
  status: "Changes of status",
  assigned: "Changes of assignee",
};

/** The activity's quick filters: everything, or one kind of event. */
export function KindFilter({ kind, onChange }: { kind?: ActivityKind; onChange: (kind?: ActivityKind) => void }) {
  return (
    <div role="group" aria-label="Show" className="flex items-center gap-0.5">
      {(["all", ...ACTIVITY_KINDS] as const).map((k) => {
        const on = (kind ?? "all") === k;
        return (
          <button
            key={k}
            type="button"
            title={TITLE[k]}
            aria-pressed={on}
            onClick={() => onChange(k === "all" ? undefined : k)}
            className="h-7 cursor-pointer rounded-md px-2 text-xs font-medium text-muted hover:bg-surface-2 hover:text-fg aria-pressed:bg-primary-soft aria-pressed:text-primary"
          >
            {LABEL[k]}
          </button>
        );
      })}
    </div>
  );
}
