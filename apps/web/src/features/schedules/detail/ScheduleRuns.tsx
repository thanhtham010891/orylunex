import { Collapsible } from "../../../shared/ui/Collapsible";
import { Section } from "../../../shared/ui/Feedback";
import { Markdown } from "../../../shared/ui/Markdown";
import { TaskRow } from "../../tasks";
import type { Schedule } from "../types";

/** The runs of a schedule that are still open. */
export function OpenRuns({ schedule }: { schedule: Schedule }) {
  const openRuns = schedule.open_runs ?? [];
  return (
    <Section
      id="open-runs-heading"
      icon="repeat"
      title="Open runs"
      count={openRuns.length || undefined}
      bodyClassName=""
    >
      {openRuns.length ? (
        <ul aria-label="Open runs" className="divide-y divide-line">
          {openRuns.map((run) => (
            <TaskRow key={run.id} task={run} showProject={false} />
          ))}
        </ul>
      ) : (
        <p className="px-4 py-3.5 text-[13px] text-muted">No open run.</p>
      )}
    </Section>
  );
}

/** What each new run of a schedule starts with: its description, with its task list read-only. */
export function RunTemplate({ schedule }: { schedule: Schedule }) {
  return (
    <Section id="template-heading" icon="file" title="Each run starts with">
      {schedule.description ? (
        <Collapsible>
          <Markdown text={schedule.description} />
        </Collapsible>
      ) : (
        <p className="text-[13px] text-muted">No description.</p>
      )}
    </Section>
  );
}
