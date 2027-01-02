import { type DragEvent, useState } from "react";
import { useLocation, useNavigate, useParams } from "react-router";
import { AttachmentPanel, filesOf, useTextFiles } from "../../features/attachments";
import { useAgentsToCall, useTeamAgents } from "../../features/agents";
import { LinksPanel, ShiftFollowers } from "../../features/dependencies";
import { TaskHistory } from "../../features/history";
import { useProjects } from "../../features/projects";
import { TaskProposalLine, TaskProposals } from "../../features/proposals";
import { TaskQuestions } from "../../features/questions";
import { RecordComment } from "../../features/speech";
import { SessionSteps } from "../../features/sessions";
import {
  type DueMove,
  isMilestone,
  isOpen,
  MilestoneProgress,
  TaskHeader,
  TaskDescription,
  TaskProperties,
  useTask,
} from "../../features/tasks";
import { useDocumentTitle } from "../../shared/lib/useDocumentTitle";
import { blockingError } from "../../shared/api/refresh";
import { QueryError, SkeletonList } from "../../shared/ui/Feedback";
import { TabbedSection } from "../../shared/ui/TabbedSection";
import { useTaskPanels } from "./useTaskPanels";

/** The page of a task. By task: an editor, a comment or uploads of one never go on to the next. */
export function TaskDetailPage() {
  const id = Number(useParams().taskId);
  return <TaskDetail key={id} id={id} />;
}

function TaskDetail({ id }: { id: number }) {
  const { data: task, isLoading, error } = useTask(id);
  useTaskPanels(id);
  const agents = useTeamAgents(task?.project?.id);
  const called = useAgentsToCall(task?.project?.id, task && isOpen(task) ? task.assignee?.id : undefined);
  const project = useProjects().data?.find((p) => p.id === task?.project?.id);
  // Apart, so that each text says and waits for its own uploads only.
  const describing = useTextFiles(id);
  const commenting = useTextFiles(id);
  // A due date changed here, or in the form that led here: the tasks that follow it may move too.
  const location = useLocation();
  const navigate = useNavigate();
  const [dueMoved, setDueMoved] = useState<DueMove | null>(
    () => (location.state as { dueMoved?: DueMove } | null)?.dueMoved ?? null,
  );
  useDocumentTitle(task?.title ?? "Task");

  if (isLoading) return <SkeletonList count={3} />;
  if (blockingError(error, task) || !task) return <QueryError error={error} what="Task" id={id} />;

  const files = (event: DragEvent) => event.dataTransfer.types.includes("Files");
  return (
    // A file dragged over the page opens the Attachments tab, where it is dropped, except over the comments or while a
    // description is being written: their boxes take it too. Dropped anywhere else, it is ignored, rather than opened by the browser in place of the page.
    <div
      onDragOver={(event) => {
        if (!files(event)) return;
        event.preventDefault();
        const taken =
          (event.target instanceof Element && event.target.closest("#comments")) ||
          event.currentTarget.querySelector("[role=tabpanel]:not([hidden]) [data-takes-files]");
        if (!taken && location.hash !== "#attachments")
          void navigate({ hash: "#attachments" }, { replace: true, state: location.state as unknown });
      }}
      onDrop={(event) => {
        if (files(event)) event.preventDefault();
      }}
    >
      <TaskHeader task={task} />
      <div className="grid items-start gap-4 lg:grid-cols-[minmax(0,1fr)_300px]">
        <div className="flex min-w-0 flex-col gap-4">
          <TabbedSection
            label="Task details"
            tabs={[
              {
                id: "description",
                icon: "file",
                title: "Description",
                content: <TaskDescription task={task} files={describing} />,
              },
              { id: "links", icon: "link", title: "Links", content: <LinksPanel task={task} /> },
              {
                id: "attachments",
                icon: "paperclip",
                title: "Attachments",
                content: <AttachmentPanel taskId={task.id} />,
              },
            ]}
          />
          {isMilestone(task) && <MilestoneProgress task={task} />}
          {task.assignee?.kind === "agent" && isOpen(task) && (
            <SessionSteps task={task.id} assignee={task.assignee.id} />
          )}
          <TaskProposals task={task.id} of={project} />
          <TaskQuestions task={task.id} project={task.project?.id} />
          <TaskHistory
            key={task.id}
            task={task}
            files={commenting}
            filesOf={filesOf}
            agents={called}
            recorder={(box) => (
              <RecordComment taskId={task.id} names={`${project?.name ?? ""}\n${task.title}`} {...box} />
            )}
          />
        </div>
        {/* Below the large screen, one column: the properties come first, not under every comment. */}
        <TaskProperties
          task={task}
          onDueMoved={setDueMoved}
          waiting={<TaskProposalLine task={task.id} />}
          agents={task.project ? agents : []}
          className="max-lg:order-first"
        />
      </div>
      <ShiftFollowers
        task={task}
        move={dueMoved}
        onDone={() => {
          setDueMoved(null);
          // Not offered again when the page is reloaded.
          // The hash stays: it names the tab that is shown.
          if (location.state) void navigate({ hash: location.hash }, { replace: true, state: null });
        }}
      />
    </div>
  );
}
