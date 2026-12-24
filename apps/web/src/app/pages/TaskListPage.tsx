import { Suspense, useState } from "react";
import { usePerson } from "../../features/account";
import { ShiftFollowers } from "../../features/dependencies";
import { useSettings } from "../../features/settings";
import { useParams } from "react-router";
import { type Project, useListedProject } from "../../features/projects";
import {
  AddTaskButton,
  newTaskHref,
  ColorDot,
  type DueMove,
  OverdueLink,
  TaskViews,
  useListParams,
  ViewTabs,
} from "../../features/tasks";
import { useDocumentTitle } from "../../shared/lib/useDocumentTitle";
import { blockingError } from "../../shared/api/refresh";
import { PageHeader, QueryError, SkeletonList } from "../../shared/ui/Feedback";
import { CalendarView, TimelineView } from "../lazyPages";

type Scope = { kind: "all" } | { kind: "home" } | { kind: "project"; project: Project };

const HEADINGS = {
  all: { title: "All tasks", subtitle: "Everything across your projects.", where: "" },
  home: { title: "Home", subtitle: "Tasks that do not belong to a project.", where: " in Home" },
};

function TaskListView({ scope }: { scope: Scope }) {
  const { view } = useListParams();
  // A task moved to another day of the calendar: the tasks that follow it may move too.
  const [moved, setMoved] = useState<{ task: { id: number; title: string }; move: DueMove } | null>(null);
  const holidays = useSettings().data?.holidays ?? [];
  const project = scope.kind === "project" ? scope.project : null;
  const filter = project ? project.id : scope.kind === "home" ? "none" : undefined;
  const heading = project
    ? // Its description, in markdown, is on the project's own page.
      { title: project.name, subtitle: "", where: " in this project" }
    : // Without a project the scope is "all" or "home".
      HEADINGS[scope.kind as "all" | "home"];
  const me = usePerson()?.id;
  const addHref = newTaskHref(project?.id);
  useDocumentTitle(scope.kind === "home" ? "" : heading.title);

  return (
    <>
      <PageHeader
        title={
          <>
            {project && <ColorDot color={project.color} className="relative -top-0.5 mr-2.5 size-3 align-middle" />}
            {heading.title}
          </>
        }
        subtitle={heading.subtitle}
        // Changing or deleting a project is on its own page.
        actions={<AddTaskButton project={project?.id} />}
      />
      {/* Its statistics are on the project's page; a list says only how many are late. */}
      <ViewTabs aside={<OverdueLink project={filter} />} />
      {view === "timeline" ? (
        <Suspense fallback={<SkeletonList />}>
          <TimelineView project={filter} />
        </Suspense>
      ) : view === "calendar" ? (
        <Suspense fallback={<SkeletonList />}>
          <CalendarView project={filter} holidays={holidays} onDueMoved={(task, move) => setMoved({ task, move })} />
        </Suspense>
      ) : (
        // The board uses the whole width. On a wider list, a title and its due date are too far apart to be read as a row.
        <div className={view === "list" ? "max-w-[1400px]" : undefined}>
          <TaskViews
            project={filter}
            statuses={project?.statuses}
            newTaskHref={addHref}
            where={heading.where}
            me={me}
          />
        </div>
      )}
      {moved && <ShiftFollowers task={moved.task} move={moved.move} onDone={() => setMoved(null)} />}
    </>
  );
}

export function AllTasksPage() {
  return <TaskListView scope={{ kind: "all" }} />;
}

export function HomePage() {
  return <TaskListView scope={{ kind: "home" }} />;
}

export function ProjectPage() {
  const id = Number(useParams().projectId);
  const project = useListedProject(id);
  if (project.isLoading) return <SkeletonList />;
  if (blockingError(project.error, project.data) || !project.data)
    return <QueryError error={project.error} what="Project" id={id} />;
  // Remount when switching projects so local state (search box, dialog) resets.
  return <TaskListView key={id} scope={{ kind: "project", project: project.data }} />;
}
