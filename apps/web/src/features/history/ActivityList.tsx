import { ActivityTimeline } from "../../shared/ui/ActivityTimeline";
import { Section } from "../../shared/ui/Feedback";
import type { Task } from "../tasks";
import { useTaskHistory } from "./api";
import { describe } from "./describe";
import type { FilesOf } from "./describeWithTasks";

/** What changed in a task, newest first: its conversation is in Comments. */
export function ActivityList({ task, filesOf }: { task: Pick<Task, "id">; filesOf?: FilesOf }) {
  const history = useTaskHistory(task.id, "changes");
  return (
    <Section
      id="activity-heading"
      icon="rotate"
      title="Activity"
      count={history.total || undefined}
      bodyClassName="px-4 py-4"
    >
      <ActivityTimeline
        history={history}
        describe={(event) => describe(event, undefined, undefined, filesOf?.(task.id))}
      />
    </Section>
  );
}
