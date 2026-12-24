import { scoped } from "../../../shared/lib/projectParam";
import type { ReactNode } from "react";
import { Breadcrumbs } from "../../../shared/ui/Feedback";
import { PriorityChip, ProjectChip, TagChip } from "../../tasks";
import { describeRule, nextRunLabel } from "../describe";
import { StateChip } from "../ScheduleChips";
import type { Schedule } from "../types";
import { ScheduleActions } from "./ScheduleActions";

function Stat({ label, value }: { label: string; value: ReactNode }) {
  return (
    <div className="card px-4 py-3">
      <dt className="text-xs text-muted">{label}</dt>
      <dd className="mt-1 text-lg font-semibold tabular-nums">{value}</dd>
    </div>
  );
}

/** The top of a schedule's page: its rule, chips and actions, a note when it is paused or ended, and its numbers. */
export function ScheduleHeader({ schedule }: { schedule: Schedule }) {
  const stateNote =
    schedule.state === "paused"
      ? schedule.rule.trigger === "fixed"
        ? "Paused: no runs are created until you resume. Times that pass meanwhile are skipped."
        : "Paused: closing the open run creates no new one until you resume."
      : schedule.state === "ended"
        ? "Ended: the rule allows no more runs. Edit the rule to continue."
        : null;

  return (
    <>
      <Breadcrumbs
        items={[
          { label: "Schedules", to: scoped("/schedules", schedule.project?.id ?? "none") },
          { label: `Schedule #${schedule.id}` },
        ]}
      />

      <div className="mb-6 flex flex-wrap items-start justify-between gap-4">
        <div className="min-w-0">
          <h1 className="text-[22px] leading-tight font-semibold tracking-tight break-words">{schedule.title}</h1>
          <p className="mt-1 text-[13px] text-fg-2">{describeRule(schedule.rule)}</p>
          <div className="mt-2 flex flex-wrap gap-1.5">
            <StateChip state={schedule.state} />
            <PriorityChip priority={schedule.priority} />
            {schedule.project && <ProjectChip project={schedule.project} link />}
            {schedule.tags.map((t) => (
              <TagChip key={t} tag={t} />
            ))}
          </div>
        </div>
        <ScheduleActions schedule={schedule} />
      </div>

      {stateNote && (
        <p className="mb-4 rounded-lg border border-warning/30 bg-warning-soft px-3 py-2.5 text-[13px] text-fg-2">
          {stateNote}
        </p>
      )}

      <dl className="mb-4 grid grid-cols-2 gap-3 md:grid-cols-4">
        <Stat label={schedule.next_run_at ? "Next run" : "Next due"} value={nextRunLabel(schedule) ?? "—"} />
        <Stat label="Runs" value={schedule.run_count} />
        <Stat label="Done in a row" value={schedule.streak} />
        <Stat label="Completion" value={`${schedule.percent_done}%`} />
      </dl>
    </>
  );
}
