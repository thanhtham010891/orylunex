import { useParams } from "react-router";
import {
  OpenRuns,
  RunHistory,
  RunTemplate,
  ScheduleActivity,
  ScheduleHeader,
  useSchedule,
} from "../../features/schedules";
import { formatDateTime } from "../../shared/lib/format";
import { useDocumentTitle } from "../../shared/lib/useDocumentTitle";
import { blockingError } from "../../shared/api/refresh";
import { QueryError, SkeletonList } from "../../shared/ui/Feedback";

export function SchedulePage() {
  const id = Number(useParams().scheduleId);
  const { data: schedule, isLoading, error } = useSchedule(id);
  useDocumentTitle(schedule?.title ?? "Schedule");

  if (isLoading) return <SkeletonList count={3} />;
  if (blockingError(error, schedule) || !schedule) return <QueryError error={error} what="Schedule" id={id} />;

  return (
    <>
      <ScheduleHeader schedule={schedule} />
      <div className="flex flex-col gap-4">
        <OpenRuns schedule={schedule} />
        <RunHistory schedule={schedule} />
        <RunTemplate schedule={schedule} />
        <ScheduleActivity scheduleId={schedule.id} />
        <p className="text-xs text-muted">
          Created {formatDateTime(schedule.created_at)} · Updated {formatDateTime(schedule.updated_at)}
        </p>
      </div>
    </>
  );
}
