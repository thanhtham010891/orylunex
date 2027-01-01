import { Suspense } from "react";
import { Outlet, Route, Routes } from "react-router";
import { SessionBoundary } from "../features/account";
import { NotFound } from "../shared/ui/Feedback";
import { Layout } from "./Layout";
import {
  AccountPage,
  ActivityPage,
  AgentsPage,
  EditProjectPage,
  EditSchedulePage,
  EditTaskPage,
  FilePage,
  JoinPage,
  MilestonesPage,
  NewProjectPage,
  NewSchedulePage,
  NewTaskPage,
  OrbitPage,
  PeoplePage,
  ProjectOverviewPage,
  ProposalPage,
  SchedulePage,
  SchedulesPage,
  SettingsPage,
  TaskDetailPage,
  TrashPage,
  WaitingPage,
} from "./lazyPages";
import { Readable, Wide } from "./Readable";
// The first screen is in the main chunk.
import { AllTasksPage, HomePage, ProjectPage } from "./pages/TaskListPage";

export function AppRoutes() {
  return (
    <Routes>
      {/* The one page without a session: a link makes one. */}
      <Route
        path="join"
        element={
          <Suspense fallback={null}>
            <JoinPage />
          </Suspense>
        }
      />
      <Route
        element={
          <SessionBoundary>
            <Layout />
          </SessionBoundary>
        }
      >
        <Route index element={<HomePage />} />
        <Route path="tasks" element={<AllTasksPage />} />
        <Route path="projects/:projectId/tasks" element={<ProjectPage />} />
        <Route
          element={
            <Wide>
              <Outlet />
            </Wide>
          }
        >
          <Route path="tasks/:taskId" element={<TaskDetailPage />} />
          <Route path="schedules/:scheduleId" element={<SchedulePage />} />
          <Route path="activity" element={<ActivityPage />} />
        </Route>
        <Route
          element={
            <Readable>
              <Outlet />
            </Readable>
          }
        >
          <Route path="waiting" element={<WaitingPage />} />
          <Route path="trash" element={<TrashPage />} />
          <Route path="settings" element={<SettingsPage />} />
          <Route path="settings/agents" element={<AgentsPage />} />
          <Route path="settings/account" element={<AccountPage />} />
          <Route path="settings/people" element={<PeoplePage />} />
          <Route path="tasks/new" element={<NewTaskPage />} />
          <Route path="tasks/:taskId/edit" element={<EditTaskPage />} />
          <Route path="tasks/:taskId/files/:fileId" element={<FilePage />} />
          <Route path="schedules" element={<SchedulesPage />} />
          <Route path="milestones" element={<MilestonesPage />} />
          <Route path="schedules/new" element={<NewSchedulePage />} />
          <Route path="schedules/:scheduleId/edit" element={<EditSchedulePage />} />
          <Route path="projects/new" element={<NewProjectPage />} />
          <Route path="projects/:projectId" element={<ProjectOverviewPage />} />
          <Route path="projects/:projectId/edit" element={<EditProjectPage />} />
          <Route path="projects/:projectId/orbit" element={<OrbitPage />} />
          <Route path="proposals/:proposalId" element={<ProposalPage />} />
          <Route path="*" element={<NotFound />} />
        </Route>
      </Route>
    </Routes>
  );
}
