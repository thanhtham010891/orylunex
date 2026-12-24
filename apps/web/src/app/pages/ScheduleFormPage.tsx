import { useParams, useSearchParams } from "react-router";
import { ScheduleForm, useSchedule } from "../../features/schedules";
import { useDocumentTitle } from "../../shared/lib/useDocumentTitle";
import { blockingError } from "../../shared/api/refresh";
import { QueryError, SkeletonList } from "../../shared/ui/Feedback";

export function NewSchedulePage() {
  const [params] = useSearchParams();
  const preset = Number(params.get("project"));
  useDocumentTitle("New schedule");
  return <ScheduleForm schedule={null} presetProject={Number.isInteger(preset) && preset > 0 ? preset : null} />;
}

export function EditSchedulePage() {
  const id = Number(useParams().scheduleId);
  const { data, isLoading, error } = useSchedule(id);
  useDocumentTitle(data ? `Edit: ${data.title}` : "Edit schedule");
  if (isLoading) return <SkeletonList count={2} />;
  if (blockingError(error, data) || !data) return <QueryError error={error} what="Schedule" id={id} />;
  return <ScheduleForm key={id} schedule={data} presetProject={null} />;
}
