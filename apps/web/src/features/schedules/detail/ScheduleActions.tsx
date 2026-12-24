import { scoped } from "../../../shared/lib/projectParam";
import { useState } from "react";
import { Link, useNavigate } from "react-router";
import { ConfirmDialog } from "../../../shared/ui/ConfirmDialog";
import { Icon } from "../../../shared/ui/Icon";
import { useActionToast } from "../../../shared/ui/Toast";
import { usePauseSchedule, useRestoreSchedule, useResumeSchedule, useTrashSchedule } from "../api";
import type { Schedule } from "../types";

/** Pause or resume, edit, and delete (with Undo) a schedule. */
export function ScheduleActions({ schedule }: { schedule: Schedule }) {
  const pause = usePauseSchedule();
  const resume = useResumeSchedule();
  const trash = useTrashSchedule();
  const restore = useRestoreSchedule();
  const { toast, fail, run } = useActionToast();
  const navigate = useNavigate();
  const busy = pause.isPending || resume.isPending || trash.isPending;
  const [confirmTrash, setConfirmTrash] = useState(false);

  async function moveToTrash() {
    try {
      await trash.mutateAsync(schedule.id);
    } catch (err) {
      fail(err);
      return;
    } finally {
      setConfirmTrash(false);
    }
    void navigate(scoped("/schedules", schedule.project?.id ?? "none"));
    toast(`"${schedule.title}" and its runs moved to trash`, {
      action: {
        label: "Undo",
        onClick: () => void run(() => restore.mutateAsync(schedule.id), "Schedule restored"),
      },
    });
  }

  return (
    <div className="flex flex-wrap gap-2">
      {schedule.state === "active" && (
        <button
          type="button"
          className="btn"
          disabled={busy}
          onClick={() => pause.mutate(schedule.id, { onSuccess: () => toast("Schedule paused"), onError: fail })}
        >
          <Icon name="pause" className="size-4" />
          Pause
        </button>
      )}
      {schedule.state === "paused" && (
        <button
          type="button"
          className="btn btn-primary"
          disabled={busy}
          onClick={() => resume.mutate(schedule.id, { onSuccess: () => toast("Schedule resumed"), onError: fail })}
        >
          <Icon name="play" className="size-4" />
          Resume
        </button>
      )}
      <Link to={`/schedules/${schedule.id}/edit`} className="btn">
        <Icon name="edit" className="size-4" />
        Edit
      </Link>
      <button type="button" className="btn btn-ghost-danger" disabled={busy} onClick={() => setConfirmTrash(true)}>
        <Icon name="trash" className="size-4" />
        Delete
      </button>
      <ConfirmDialog
        open={confirmTrash}
        title="Move schedule to trash?"
        message={`"${schedule.title}" and its runs move to the trash. You can restore them from there.`}
        confirmText="Move to trash"
        busy={trash.isPending}
        onCancel={() => setConfirmTrash(false)}
        onConfirm={() => void moveToTrash()}
      />
    </div>
  );
}
