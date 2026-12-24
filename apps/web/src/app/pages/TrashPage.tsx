import { useState } from "react";
import { useIsAdmin } from "../../features/account";
import { TrashedSchedules, useScheduleTrashPages } from "../../features/schedules";
import { useSettings } from "../../features/settings";
import { TrashedTasks, useEmptyTrash, useTrashPages } from "../../features/tasks";
import { plural } from "../../shared/lib/format";
import { useDocumentTitle } from "../../shared/lib/useDocumentTitle";
import { ConfirmDialog } from "../../shared/ui/ConfirmDialog";
import { EmptyState, PageHeader, QueryError, SkeletonList } from "../../shared/ui/Feedback";
import { Icon } from "../../shared/ui/Icon";
import { ShowMore } from "../../shared/ui/ShowMore";
import { useActionToast } from "../../shared/ui/Toast";

export function TrashPage() {
  const admin = useIsAdmin();
  const { data: settings } = useSettings();
  useDocumentTitle("Trash");
  const tasks = useTrashPages();
  const schedules = useScheduleTrashPages();
  const count = tasks.total + schedules.total;
  const isLoading = tasks.isLoading || schedules.isLoading;
  const error = tasks.error ?? schedules.error;
  const empty = useEmptyTrash();
  const { toast, fail } = useActionToast();
  const [confirmEmpty, setConfirmEmpty] = useState(false);

  return (
    <>
      <PageHeader
        title="Trash"
        subtitle={`Deleted tasks and schedules are kept for ${plural(settings?.trash_retention_days ?? 30, "day")}, then removed permanently.`}
        actions={
          admin &&
          count > 0 && (
            <button
              type="button"
              className="btn btn-ghost-danger"
              disabled={empty.isPending}
              onClick={() => setConfirmEmpty(true)}
            >
              <Icon name="trash" className="size-4" />
              {empty.isPending ? "Emptying…" : "Empty trash"}
            </button>
          )
        }
      />

      {isLoading ? (
        <SkeletonList />
      ) : error ? (
        <QueryError error={error} what="Trash" />
      ) : count === 0 ? (
        <EmptyState icon="trash" title="Trash is empty" message="Tasks and schedules you delete will appear here." />
      ) : (
        <div className="flex flex-col gap-4">
          <TrashedSchedules schedules={schedules.items} canPurge={admin} />
          <ShowMore list={schedules} shown={schedules.items.length} what="schedules" />
          <TrashedTasks tasks={tasks.items} canPurge={admin} />
          <ShowMore list={tasks} shown={tasks.items.length} what="tasks" />
        </div>
      )}

      <ConfirmDialog
        open={confirmEmpty}
        title="Empty trash?"
        message={`${plural(count, "item")} will be permanently deleted. This cannot be undone.`}
        confirmText="Empty trash"
        onCancel={() => setConfirmEmpty(false)}
        onConfirm={() => {
          empty.mutate(undefined, {
            onSuccess: ({ deleted }) => toast(`${plural(deleted, "item")} deleted permanently`),
            onError: fail,
          });
          setConfirmEmpty(false);
        }}
      />
    </>
  );
}
