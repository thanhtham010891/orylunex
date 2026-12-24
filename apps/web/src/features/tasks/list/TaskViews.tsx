import { Suspense } from "react";
import { Link } from "react-router";
import { plural } from "../../../shared/lib/format";
import { EmptyState, QueryError, SkeletonList } from "../../../shared/ui/Feedback";
import { code, loadable } from "../../../shared/ui/loadable";
import type { ProjectStatus } from "../../projects";
import { TASK_PAGE, useLoadedTask, useTaskPages } from "../api";
import { ShowMore } from "../../../shared/ui/ShowMore";
import type { Task, TaskQuery } from "../types";
import { AddTaskLine } from "./AddTaskLine";
import { useListParams } from "./listParams";
import { parseSearch, writeSearch } from "./searchQuery";
import { TrashTaskDialog } from "../TrashTaskDialog";
import { TaskRow } from "./TaskRow";
import { useListKeys } from "./useListKeys";
import { SelectedTasks, SelectToggle } from "./SelectedTasks";
import { useSelection } from "./useSelection";
import { DEFAULT_SORT, TaskToolbar } from "./TaskToolbar";

// The board is loaded when it is first shown: the first screen is the list.
export const boardCode = code(() => import("../board/TaskBoard"));
const TaskBoard = loadable(boardCode, (m) => m.TaskBoard);

/**
 * The list or the board of a scope's tasks, with search and filters kept in the URL.
 * `project` is the project's id, "none" for Home, or undefined for all tasks.
 */
export function TaskViews({
  project,
  statuses,
  newTaskHref,
  where,
  me,
}: {
  project: number | "none" | undefined;
  /** The project's statuses: its board columns and status filter. */
  statuses?: ProjectStatus[];
  newTaskHref: string;
  /** Ends "No tasks … yet": "", " in Home" or " in this project". */
  where: string;
  /** The id of whoever is signed in. */
  me?: number;
}) {
  const { view, status, statusId, sorts, sortKey, search, update, setSearch, clearFilters } = useListParams(
    statuses,
    project !== undefined,
  );
  const showProject = project === undefined;
  const sort = sorts[sortKey] ?? DEFAULT_SORT;
  const query: TaskQuery = {
    // A project lists its own statuses (URL `status_id`); elsewhere the tabs are the categories (URL `status`). The
    // board shows them all, as its columns.
    status: statuses || view === "board" ? "all" : status,
    status_id: view === "board" ? undefined : statusId,
    type: search.types.join(",") || undefined,
    q: search.text.trim() || undefined,
    project,
    priority: search.priority,
    tag: search.tags,
    overdue: search.overdue || undefined,
    assignee: search.assignee,
    sort: sort.sort,
    order: sort.order,
  };
  // The board's columns load their own tasks.
  const list = useTaskPages(query, TASK_PAGE, view === "list");
  const selection = useSelection(JSON.stringify([view, query]));
  const keys = useListKeys(selection.selecting ? selection.toggle : undefined);
  const loaded = useLoadedTask();
  // The board has no one list of its tasks: they are found among those its columns loaded.
  const selected =
    view === "board"
      ? [...selection.ids].map(loaded).filter((t): t is Task => t !== undefined)
      : list.tasks.filter((t) => selection.ids.has(t.id));
  const allSelected = list.tasks.length > 0 && selected.length === list.tasks.length;
  const written = writeSearch(search);
  const filtered = !!(written || query.status !== "all" || statusId);

  const toggle = <SelectToggle selecting={selection.selecting} onStart={selection.start} onStop={selection.stop} />;
  const after = (
    <>
      {keys.trashing && <TrashTaskDialog task={keys.trashing} onClose={keys.stopTrashing} />}
      <SelectedTasks
        tasks={selected}
        left={selection.left}
        home={project === "none"}
        onClear={() => selection.set([])}
      />
    </>
  );
  const toolbar = {
    search: written,
    onSearch: (text: string) => setSearch(parseSearch(text)),
    sortKey,
    sorts,
    onChange: update,
  };
  // All tasks has no such line: it would not say which project.
  const line = project !== undefined && <AddTaskLine query={query} me={me} hidden={selection.selecting} />;
  if (view === "board") {
    return (
      <>
        <TaskToolbar {...toolbar} />
        <div className="-mt-1 mb-2 flex justify-end">{toggle}</div>
        <Suspense fallback={<SkeletonList />}>
          <TaskBoard
            filter={query}
            statuses={statuses}
            add={line}
            showProject={showProject}
            selected={selection.selecting ? selection.ids : undefined}
            onSelect={selection.toggle}
          />
        </Suspense>
        {after}
      </>
    );
  }
  return (
    <>
      <TaskToolbar {...toolbar} status={status} statuses={statuses} statusId={statusId} />
      {line}

      {list.isLoading ? (
        <SkeletonList />
      ) : list.error ? (
        <QueryError error={list.error} what="Tasks" />
      ) : list.tasks.length > 0 ? (
        <>
          <div className="card overflow-hidden">
            <div className="flex h-9 items-center gap-3 border-b border-line bg-surface-2/50 px-4 text-xs font-medium text-muted">
              {selection.selecting && (
                <input
                  type="checkbox"
                  aria-label="Select all shown"
                  checked={allSelected}
                  onChange={() => selection.set(allSelected ? [] : list.tasks.map((t) => t.id))}
                  className="size-4 cursor-pointer accent-primary"
                />
              )}
              <span className="mr-auto">{plural(list.total, "task")}</span>
              {toggle}
            </div>
            <ul aria-label="Tasks" aria-keyshortcuts="j k x e Delete" data-list-keys className="divide-y divide-line">
              {list.tasks.map((t) => (
                <TaskRow
                  key={t.id}
                  task={t}
                  showProject={showProject}
                  selected={selection.selecting ? selection.ids.has(t.id) : undefined}
                  onSelect={selection.toggle}
                />
              ))}
            </ul>
          </div>
          <ShowMore list={list} shown={list.tasks.length} className="mt-4" />
          {after}
        </>
      ) : (
        <EmptyState
          icon={filtered ? "search" : "checklist"}
          title={filtered ? "No matching tasks" : `No tasks${where} yet`}
          message={filtered ? "Try a different search or filter." : "Create a task to get started."}
          action={
            filtered ? (
              <button type="button" className="btn" onClick={clearFilters}>
                Clear filters
              </button>
            ) : line ? undefined : (
              <Link to={newTaskHref} className="btn btn-primary">
                Create task
              </Link>
            )
          }
        />
      )}
    </>
  );
}
