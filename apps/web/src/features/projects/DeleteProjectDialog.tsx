import type { ReactNode } from "react";
import { useNavigate } from "react-router";
import { plural } from "../../shared/lib/format";
import { ConfirmDialog } from "../../shared/ui/ConfirmDialog";
import { useActionToast } from "../../shared/ui/Toast";
import { useDeleteProject } from "./api";
import type { Project } from "./types";

/** Confirms, then deletes the project. Its tasks and schedules go to the trash: a task never leaves its project. */
export function DeleteProjectDialog({
  project,
  open,
  onClose,
  children,
}: {
  project: Project;
  open: boolean;
  onClose: () => void;
  children?: ReactNode;
}) {
  const { toast, fail } = useActionToast();
  const navigate = useNavigate();
  const remove = useDeleteProject(() => {
    toast("Project deleted");
    void navigate("/");
  });

  return (
    <ConfirmDialog
      open={open}
      title="Delete project?"
      message={
        project.task_count > 0
          ? `"${project.name}" will be permanently deleted. Its ${plural(project.task_count, "task")} and its schedules move to the trash; restored, they go to Home.`
          : `"${project.name}" will be permanently deleted.`
      }
      confirmText="Delete project"
      danger
      busy={remove.isPending}
      onCancel={onClose}
      onConfirm={() => remove.mutate(project.id, { onError: fail, onSettled: onClose })}
    >
      {children}
    </ConfirmDialog>
  );
}
