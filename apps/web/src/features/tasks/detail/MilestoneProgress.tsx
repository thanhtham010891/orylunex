import { Section } from "../../../shared/ui/Feedback";
import { blockerProgress } from "../format";
import type { Task } from "../types";

/** How close a milestone is: the share of the tasks leading to it that are done. */
export function MilestoneProgress({ task }: { task: Task }) {
  const { done, total } = blockerProgress(task);
  return (
    <Section id="milestone-heading" icon="diamond" title="Progress" count={total ? `${done}/${total}` : undefined}>
      {total ? (
        <>
          <div className="mb-2 h-1.5 overflow-hidden rounded-full bg-surface-2" aria-hidden="true">
            <div
              className="h-full rounded-full bg-success transition-[width] duration-300"
              style={{ width: `${(done / total) * 100}%` }}
            />
          </div>
          <p className="text-[13px] text-muted">
            {done === total
              ? "Every task leading to this milestone is done."
              : `${done} of ${total} tasks leading to this milestone ${done === 1 ? "is" : "are"} done.`}
          </p>
        </>
      ) : (
        <p className="text-[13px] text-muted">
          Add the tasks that lead to this milestone with Add blocker in the Links tab.
        </p>
      )}
    </Section>
  );
}
