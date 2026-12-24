import type { ReactNode } from "react";
import { ActivityTimeline, Quoted as Q, type DescribedEvent } from "../../shared/ui/ActivityTimeline";
import { Section } from "../../shared/ui/Feedback";
import { PRIORITY_LABEL } from "../tasks";
import { useScheduleHistory } from "./api";
import { describeRule } from "./describe";
import type { ScheduleEvent } from "./types";

function describe(event: ScheduleEvent): DescribedEvent {
  switch (event.type) {
    case "created":
      return { icon: "plus", lines: ["Created the schedule"] };
    case "updated": {
      const c = event.changes;
      const lines: ReactNode[] = [];
      if (c.template) lines.push("Edited the content of future runs");
      if (c.priority)
        lines.push(
          <>
            Priority: {PRIORITY_LABEL[c.priority.from]} → {PRIORITY_LABEL[c.priority.to]}
          </>,
        );
      if (c.project)
        lines.push(
          c.project.to ? (
            <>
              Moved to project <Q>{c.project.to.name}</Q>
            </>
          ) : (
            "Moved to Home"
          ),
        );
      if (c.rule)
        lines.push(
          <>
            Rule: {describeRule(c.rule.from)} → {describeRule(c.rule.to)}
          </>,
        );
      return { icon: "edit", lines };
    }
    case "paused":
      return { icon: "pause", lines: ["Paused"] };
    case "resumed":
      return { icon: "play", lines: ["Resumed"] };
    case "ended":
      return {
        icon: "checkCircle",
        lines: [event.changes.reason === "until" ? "Ended: reached its last date" : "Ended: all runs were made"],
      };
    case "trashed":
      return {
        icon: "trash",
        lines: [
          event.changes.reason === "project_deleted" && event.changes.project ? (
            <>
              Moved to the trash with project <Q>{event.changes.project.name}</Q>
            </>
          ) : (
            "Moved to the trash"
          ),
        ],
      };
    case "restored":
      return { icon: "rotate", lines: ["Restored from the trash"] };
  }
}

/** History of a schedule, newest first. Runs have their own activity on their task page. */
export function ScheduleActivity({ scheduleId }: { scheduleId: number }) {
  const history = useScheduleHistory(scheduleId);
  return (
    <Section
      id="activity-heading"
      icon="rotate"
      title="Activity"
      count={history.total || undefined}
      bodyClassName="px-4 py-4"
    >
      <ActivityTimeline history={history} describe={describe} />
    </Section>
  );
}
