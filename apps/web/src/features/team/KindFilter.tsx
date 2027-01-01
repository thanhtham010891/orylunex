import { ACTIVITY_KINDS, type ActivityKind } from "../history";

const LABEL: Record<ActivityKind | "all", string> = {
  all: "Everything",
  comments: "Talk",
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
    <div role="group" aria-label="Show" className="flex flex-wrap gap-1.5">
      {(["all", ...ACTIVITY_KINDS] as const).map((k) => (
        <button
          key={k}
          type="button"
          title={TITLE[k]}
          aria-pressed={(kind ?? "all") === k}
          onClick={() => onChange(k === "all" ? undefined : k)}
          className="cursor-pointer rounded-full border border-line bg-surface px-3 py-1 text-[13px] text-fg-2 hover:text-fg aria-pressed:border-fg aria-pressed:bg-fg aria-pressed:text-bg"
        >
          {LABEL[k]}
        </button>
      ))}
    </div>
  );
}
