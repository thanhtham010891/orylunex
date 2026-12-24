import { Fragment, type ReactNode, useId, useState } from "react";
import { Link, NavLink, useLocation } from "react-router";
import { useProjects } from "../features/projects";
import { useWaitingCounts } from "../features/questions";
import { useActiveScheduleCount, useScheduleTrashCount } from "../features/schedules";
import { ColorDot, useStats, useTrashCount } from "../features/tasks";
import { plural } from "../shared/lib/format";
import { parseProject, type ProjectScope, scoped } from "../shared/lib/projectParam";
import { Icon, type IconName } from "../shared/ui/Icon";
import { useProjectShown, VIEWS } from "./projectShown";

/** On the folded sidebar (large screens only): text that stays the name of its control, but is not shown. */
export const FOLDED_TEXT = "group-data-folded/side:sr-only";

function Count({ value, label }: { value: number | undefined; label: string }) {
  if (!value) return null;
  return (
    // A plain span cannot be named (aria-label): the number is shown, and read with its meaning.
    <span className={`text-xs font-medium text-muted tabular-nums group-aria-[current=page]:text-fg-2 ${FOLDED_TEXT}`}>
      <span aria-hidden="true">{value}</span>
      <span className="sr-only">{`, ${value} ${label}`}</span>
    </span>
  );
}

const navClass =
  "group flex h-10 lg:h-8 shrink-0 items-center gap-2.5 rounded-lg px-2.5 text-[13px] font-medium text-fg-2 transition-colors hover:bg-surface-3 hover:text-fg aria-[current=page]:bg-surface aria-[current=page]:text-fg aria-[current=page]:shadow-xs aria-[current=page]:ring-1 aria-[current=page]:ring-line group-data-folded/side:justify-center group-data-folded/side:px-0";

const waitingText = (count: number) => `${plural(count, "question")} waiting`;

/** A dot on an icon, where there is no room for a number. The name of what it is on says it in words. */
export function Dot() {
  return (
    <span aria-hidden="true" className="absolute -top-1 -right-1 size-2 rounded-full bg-primary ring-2 ring-sidebar" />
  );
}

/** Beside a scope whose views are closed: how many questions wait in it, a link to them. */
function WaitingMark({ scope, name, count }: { scope: ProjectScope; name: string; count: number }) {
  const text = `${waitingText(count)} in ${name}`;
  return (
    <Link
      to={scoped("/waiting", scope)}
      aria-label={text}
      title={text}
      className="flex h-10 shrink-0 items-center gap-1 rounded-lg px-1.5 text-xs font-semibold text-primary tabular-nums hover:bg-surface-3 lg:h-8"
    >
      <Icon name="message" className="size-3.5" />
      {count}
    </Link>
  );
}

/** A link to a view of one scope: current only for that scope. */
function ViewLink({
  path,
  project,
  icon,
  label,
  count,
  tip,
  dot,
}: {
  path: string;
  project: ProjectScope;
  icon: IconName;
  label: string;
  count?: ReactNode;
  tip?: string;
  dot?: boolean;
}) {
  const { pathname, search } = useLocation();
  const current = pathname === path && parseProject(new URLSearchParams(search).get("project")) === project;
  return (
    <Link to={scoped(path, project)} aria-current={current ? "page" : undefined} className={navClass} title={tip}>
      <span className="relative">
        <Icon name={icon} className="size-4" />
        {dot && <Dot />}
      </span>
      <span className={`flex-1 truncate ${FOLDED_TEXT}`}>{label}</span>
      {count}
    </Link>
  );
}

/** The views of the open project, or of Home, under its link. Folded, their icons name them in a tooltip. */
function ScopeViews({ project, folded }: { project: ProjectScope; folded: boolean }) {
  const { data: stats } = useStats(project);
  const waiting = useWaitingCounts().in(project);
  const { data: active = 0 } = useActiveScheduleCount(project);
  // A project's overview, tasks and settings are pages of their own, current without a project in their address; Home's
  // tasks are its own link.
  const overview = project !== "none" && (
    <ViewLink
      path={`/projects/${project}`}
      project="none"
      icon="file"
      label="Overview"
      tip={folded ? "Overview" : undefined}
    />
  );
  const tasks = project !== "none" && (
    <ViewLink
      path={`/projects/${project}/tasks`}
      project="none"
      icon="layers"
      label="Tasks"
      count={<Count value={stats && stats.open + stats.in_progress + stats.pending} label="open" />}
      tip={folded ? "Tasks" : undefined}
    />
  );
  const settings = project !== "none" && (
    <ViewLink
      path={`/projects/${project}/edit`}
      project="none"
      icon="settings"
      label="Settings"
      tip={folded ? "Project settings" : undefined}
    />
  );
  const counts = [<Count value={waiting} label="waiting" />, <Count value={active} label="active" />];
  return (
    <div className="ml-[17px] flex flex-col gap-0.5 border-l border-line pl-1.5 group-data-folded/side:ml-0 group-data-folded/side:border-0 group-data-folded/side:pl-0">
      {overview}
      {tasks}
      {VIEWS.map(([label, path, icon], i) => (
        <ViewLink
          key={path}
          path={path}
          project={project}
          icon={icon}
          label={label}
          count={counts[i]}
          tip={folded ? (path === "/waiting" && waiting ? `${label}: ${waitingText(waiting)}` : label) : undefined}
          dot={folded && path === "/waiting" && waiting > 0}
        />
      ))}
      {settings}
    </div>
  );
}

/** The links to Home and the projects, each opening its views (one open at a time), to the trash and the settings,
 * with their counts, and beside those not open the questions that wait. Folded, each link shows its icon (a project, its
 * color), with a dot when questions wait, and names itself in a tooltip. */
export function Navigation({ folded = false }: { folded?: boolean }) {
  const waiting = useWaitingCounts();
  /** What a scope's own link does not show: folded, all but its name; its open views show what waits themselves. */
  const waits = (scope: ProjectScope) => (scope === open ? 0 : waiting.in(scope));
  const tip = (name: string, ...more: (string | false | 0)[]) =>
    folded ? [name, ...more.filter(Boolean)].join(" · ") : undefined;
  const scopeTip = (name: string, scope: ProjectScope, paused = false) =>
    tip(name, paused && "agents paused", waits(scope) && waitingText(waits(scope)));
  const { data: projects = [] } = useProjects();
  const { data: home } = useStats("none");
  const { data: trashed = 0 } = useTrashCount();
  const { data: trashedSchedules = 0 } = useScheduleTrashCount();
  const projectsId = useId();
  // The scope whose views show: the one the page is about, else the last one opened.
  const shown = useProjectShown();
  const [open, setOpen] = useState<ProjectScope>(shown ?? "none");
  if (shown !== undefined && shown !== open) setOpen(shown);

  return (
    <div className="flex flex-1 flex-col gap-5 overflow-y-auto px-3 pt-px pb-4 group-data-folded/side:px-2">
      <nav aria-label="Home" className="flex flex-col gap-0.5">
        <div className="flex">
          <NavLink to="/" end className={`${navClass} min-w-0 flex-1`} title={scopeTip("Home", "none")}>
            <span className="relative">
              <Icon name="home" className="size-4" />
              {folded && waits("none") > 0 && <Dot />}
            </span>
            <span className={`flex-1 truncate ${FOLDED_TEXT}`}>Home</span>
            <Count value={home && home.open + home.in_progress + home.pending} label="open" />
            {folded && <Count value={waits("none")} label="waiting" />}
          </NavLink>
          {!folded && waits("none") > 0 && <WaitingMark scope="none" name="Home" count={waits("none")} />}
        </div>
        {open === "none" && <ScopeViews project="none" folded={folded} />}
      </nav>

      <nav aria-labelledby={projectsId} className="flex flex-col gap-0.5">
        <div className="flex h-7 items-center justify-between pr-1 pl-2.5 group-data-folded/side:justify-center group-data-folded/side:p-0">
          <span id={projectsId} className={`eyebrow ${FOLDED_TEXT}`}>
            Projects
          </span>
          <Link
            to="/projects/new"
            className="btn btn-ghost size-6 rounded-md px-0"
            aria-label="New project"
            title="New project"
          >
            <Icon name="plus" className="size-3.5" />
          </Link>
        </div>
        {projects.map((p) => (
          <Fragment key={p.id}>
            <div className="flex">
              <Link
                to={`/projects/${p.id}/tasks`}
                className={`${navClass} min-w-0 flex-1`}
                title={scopeTip(p.name, p.id, !!p.agents_paused_at)}
              >
                <span className="relative flex">
                  <ColorDot color={p.color} className="mx-[3px] size-2.5" />
                  {folded && waits(p.id) > 0 && <Dot />}
                </span>
                <span className={`flex-1 truncate ${FOLDED_TEXT}`}>{p.name}</span>
                {p.agents_paused_at && (
                  <span title={folded ? undefined : "Agents paused"} className={`text-warning ${FOLDED_TEXT}`}>
                    <Icon name="pause" className="size-3.5" />
                    <span className="sr-only">, agents paused</span>
                  </span>
                )}
                <Count value={p.unfinished_count} label="open" />
                {folded && <Count value={waits(p.id)} label="waiting" />}
              </Link>
              {!folded && waits(p.id) > 0 && <WaitingMark scope={p.id} name={p.name} count={waits(p.id)} />}
            </div>
            {open === p.id && <ScopeViews project={p.id} folded={folded} />}
          </Fragment>
        ))}
        {projects.length === 0 && (
          <Link
            to="/projects/new"
            className="rounded-lg px-2.5 py-1.5 text-[13px] text-muted hover:text-fg group-data-folded/side:hidden"
          >
            No projects yet. Create one
          </Link>
        )}
      </nav>

      <nav aria-label="Other" className="mt-auto flex flex-col gap-0.5 border-t border-line pt-3">
        <NavLink to="/trash" className={navClass} title={tip("Trash")}>
          <Icon name="trash" className="size-4" />
          <span className={`flex-1 truncate ${FOLDED_TEXT}`}>Trash</span>
          <Count value={trashed + trashedSchedules} label="in trash" />
        </NavLink>
        <NavLink to="/settings" className={navClass} title={tip("Settings")}>
          <Icon name="settings" className="size-4" />
          <span className={`flex-1 truncate ${FOLDED_TEXT}`}>Settings</span>
        </NavLink>
      </nav>
    </div>
  );
}
