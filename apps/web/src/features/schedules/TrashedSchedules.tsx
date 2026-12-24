import { plural } from "../../shared/lib/format";
import { TrashedList } from "../../shared/ui/TrashedList";
import { usePurgeSchedule, useRestoreSchedule } from "./api";
import { describeRule } from "./describe";
import type { Schedule } from "./types";

/** Schedules in the trash, with their runs: each can be restored, or deleted forever after a confirmation by who
 * may (`canPurge`). */
export function TrashedSchedules({ schedules, canPurge }: { schedules: Schedule[]; canPurge: boolean }) {
  const restore = useRestoreSchedule();
  const purge = usePurgeSchedule();
  return (
    <TrashedList
      items={schedules}
      label="Deleted schedules"
      icon="repeat"
      meta={(schedule) => (
        <>
          <span>{describeRule(schedule.rule)}</span>
          <span>· {plural(schedule.run_count, "run")}</span>
          <span>·</span>
        </>
      )}
      restore={restore.mutateAsync}
      restoring={restore.isPending}
      purge={
        canPurge
          ? {
              run: purge.mutateAsync,
              warning: (schedule) =>
                `"${schedule.title}" and its ${plural(schedule.run_count, "run")} will be permanently deleted.`,
              done: "Schedule deleted permanently",
            }
          : undefined
      }
    />
  );
}
