import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { matchPath } from "react-router";
import { boardCode, taskQuery } from "../features/tasks";
import { type Code, code, loadable, preload } from "../shared/ui/loadable";

// Every page but the first screen (the task list) is loaded when first needed.
const pages = {
  waiting: code(() => import("./pages/WaitingPage")),
  activity: code(() => import("./pages/ActivityPage")),
  milestones: code(() => import("./pages/MilestonesPage")),
  trash: code(() => import("./pages/TrashPage")),
  settings: code(() => import("./pages/SettingsPage")),
  agents: code(() => import("./pages/AgentsPage")),
  account: code(() => import("./pages/AccountPage")),
  people: code(() => import("./pages/PeoplePage")),
  join: code(() => import("./pages/JoinPage")),
  taskForm: code(() => import("./pages/TaskFormPage")),
  taskDetail: code(() => import("./pages/TaskDetailPage")),
  file: code(() => import("./pages/FilePage")),
  schedules: code(() => import("./pages/SchedulesPage")),
  schedule: code(() => import("./pages/SchedulePage")),
  scheduleForm: code(() => import("./pages/ScheduleFormPage")),
  projectForm: code(() => import("./pages/ProjectFormPage")),
  project: code(() => import("./pages/ProjectOverviewPage")),
  orbit: code(() => import("./pages/OrbitPage")),
  wiki: code(() => import("./pages/WikiPage")),
  timeline: code(() => import("../features/timeline")),
  calendar: code(() => import("../features/calendar")),
  followers: code(() => import("../features/dependencies")),
  timeZone: code(() => import("./TimeZoneBanner")),
  palette: code(() => import("./CommandPalette")),
  // Without its code (the server was updated meanwhile) the counts still come with each ring, and the app goes on.
  watch: code(() => import("./WaitingWatch").catch(() => ({ WaitingWatch: () => null }))),
  help: code(() => import("./ShortcutsHelp")),
  orbitMark: code(() => import("./OrbitMark").catch(() => ({ OrbitMark: () => null }))),
  proposal: code(() => import("./pages/ProposalPage")),
};

export const WaitingPage = loadable(pages.waiting, (m) => m.WaitingPage);
export const ActivityPage = loadable(pages.activity, (m) => m.ActivityPage);
export const MilestonesPage = loadable(pages.milestones, (m) => m.MilestonesPage);
export const TrashPage = loadable(pages.trash, (m) => m.TrashPage);
export const SettingsPage = loadable(pages.settings, (m) => m.SettingsPage);
export const AgentsPage = loadable(pages.agents, (m) => m.AgentsPage);
export const AccountPage = loadable(pages.account, (m) => m.AccountPage);
export const PeoplePage = loadable(pages.people, (m) => m.PeoplePage);
export const JoinPage = loadable(pages.join, (m) => m.JoinPage);
export const NewTaskPage = loadable(pages.taskForm, (m) => m.NewTaskPage);
export const EditTaskPage = loadable(pages.taskForm, (m) => m.EditTaskPage);
export const TaskDetailPage = loadable(pages.taskDetail, (m) => m.TaskDetailPage);
export const FilePage = loadable(pages.file, (m) => m.FilePage);
export const SchedulesPage = loadable(pages.schedules, (m) => m.SchedulesPage);
export const SchedulePage = loadable(pages.schedule, (m) => m.SchedulePage);
export const NewSchedulePage = loadable(pages.scheduleForm, (m) => m.NewSchedulePage);
export const EditSchedulePage = loadable(pages.scheduleForm, (m) => m.EditSchedulePage);
export const NewProjectPage = loadable(pages.projectForm, (m) => m.NewProjectPage);
export const EditProjectPage = loadable(pages.projectForm, (m) => m.EditProjectPage);
export const ProjectOverviewPage = loadable(pages.project, (m) => m.ProjectOverviewPage);
export const WikiPage = loadable(pages.wiki, (m) => m.WikiPage);
export const OrbitPage = loadable(pages.orbit, (m) => m.OrbitPage);
/** Not a page but a tab of the task list, the first screen: loaded when it is opened. */
export const TimelineView = loadable(pages.timeline, (m) => m.TimelineView);
export const CalendarView = loadable(pages.calendar, (m) => m.CalendarView);
/** Not a page: asks whether the tasks after one that moved in the calendar move too. */
export const ShiftFollowers = loadable(pages.followers, (m) => m.ShiftFollowers);
/** Not a page: a line on Home until the settings are saved once. */
export const TimeZoneBanner = loadable(pages.timeZone, (m) => m.TimeZoneBanner);
/** Not a page, and never seen: follows how much waits, and tells of it. */
export const WaitingWatch = loadable(pages.watch, (m) => m.WaitingWatch);
/** Not a page: the list of the keyboard shortcuts, shown by "?". */
export const ShortcutsHelp = loadable(pages.help, (m) => m.ShortcutsHelp);
/** Not a page: how orbit stands, beside its link in the sidebar. */
export const OrbitMark = loadable(pages.orbitMark, (m) => m.OrbitMark);
export const ProposalPage = loadable(pages.proposal, (m) => m.ProposalPage);
/** Not a page: the ⌘K finder. Its code starts loading with the app (`usePrefetchFinder`), not as part of the first visit. */
export const CommandPalette = loadable(pages.palette, (m) => m.CommandPalette);

export function usePrefetchFinder() {
  useEffect(() => {
    preload(pages.palette);
  }, []);
}

/** The code of each lazy page by path, most specific first. */
const BY_PATH: [string, Code<unknown>][] = [
  ["/join", pages.join],
  ["/waiting", pages.waiting],
  ["/activity", pages.activity],
  ["/milestones", pages.milestones],
  ["/trash", pages.trash],
  ["/settings", pages.settings],
  ["/settings/agents", pages.agents],
  ["/settings/account", pages.account],
  ["/settings/people", pages.people],
  ["/tasks/new", pages.taskForm],
  ["/tasks/:taskId/edit", pages.taskForm],
  ["/tasks/:taskId/files/:fileId", pages.file],
  ["/tasks/:taskId", pages.taskDetail],
  ["/schedules", pages.schedules],
  ["/schedules/new", pages.scheduleForm],
  ["/schedules/:scheduleId/edit", pages.scheduleForm],
  ["/schedules/:scheduleId", pages.schedule],
  ["/proposals/:proposalId", pages.proposal],
  ["/projects/new", pages.projectForm],
  ["/projects/:projectId/edit", pages.projectForm],
  ["/projects/:projectId/orbit", pages.orbit],
  ["/projects/:projectId/wiki/:pageId?", pages.wiki],
  ["/projects/:projectId", pages.project],
];

/** The task lists are part of the first visit; their other views (URL `view`) are not. */
const LISTS = ["/", "/tasks", "/projects/:projectId/tasks"];
const VIEWS = new Map<string | null, Code<unknown>>([
  ["board", boardCode],
  ["timeline", pages.timeline],
  ["calendar", pages.calendar],
]);

/** Starts loading the code of the page at an address, if it is not part of the first visit. */
export function prefetchPage({ pathname, search }: { pathname: string; search: string }) {
  if (LISTS.some((pattern) => matchPath(pattern, pathname)))
    return preload(VIEWS.get(new URLSearchParams(search).get("view")));
  preload(BY_PATH.find(([pattern]) => matchPath(pattern, pathname))?.[1]);
}

/** How long the pointer or the focus rests on a link to a task before the task is read: `j` held down crosses many. */
const REST_MS = 100;

/**
 * Pointing at a link, or moving the focus to it, starts loading the page it leads to: the sidebar, task
 * rows and every other in-app link, with one listener. Staying on a link to a task reads the task too.
 */
export function usePrefetchOnHover() {
  const client = useQueryClient();
  useEffect(() => {
    let resting: Element | null = null;
    let timer: number | undefined;
    function onPoint(event: Event) {
      const link = event.target instanceof Element ? event.target.closest("a[href]") : null;
      if (link === resting) return;
      window.clearTimeout(timer);
      resting = link;
      if (!(link instanceof HTMLAnchorElement) || link.origin !== window.location.origin) return;
      prefetchPage(link);
      const id = Number(matchPath("/tasks/:taskId", link.pathname)?.params.taskId);
      if (Number.isInteger(id)) timer = window.setTimeout(() => void client.prefetchQuery(taskQuery(id)), REST_MS);
    }
    document.addEventListener("pointerover", onPoint);
    document.addEventListener("focusin", onPoint);
    return () => {
      window.clearTimeout(timer);
      document.removeEventListener("pointerover", onPoint);
      document.removeEventListener("focusin", onPoint);
    };
  }, [client]);
}
