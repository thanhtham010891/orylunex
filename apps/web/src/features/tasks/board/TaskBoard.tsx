import { type ReactNode, useCallback, useState } from "react";
import { describeError } from "../../../shared/api/errors";
import { useToast } from "../../../shared/ui/Toast";
import type { ProjectStatus } from "../../projects";
import { useMoveTask } from "../api";
import { STATUS_LABEL, statusLabel } from "../format";
import type { Place, StatusChange, Task, TaskQuery } from "../types";
import { useTaskActions } from "../useTaskActions";
import { BoardColumn } from "./BoardColumn";
import { useColumnKeys } from "./useColumnKeys";
import { columnsOf, inColumn, refusal, type Column, type Move } from "./columns";

const NO_SELECT = () => {};

/** The category above the first column of its statuses, unless that column is its only one and is named as it. */
function caption(column: { category: ProjectStatus["category"]; label: string }, statuses: ProjectStatus[]) {
  const label = STATUS_LABEL[column.category];
  const alone = statuses.filter((s) => s.category === column.category).length === 1;
  return alone && column.label.toLowerCase() === label.toLowerCase() ? null : label;
}

/**
 * Kanban board of the tasks matching `filter`: one column per status of the project (`statuses`), or per category
 * for all tasks and Home. Dragging a card to another column changes its status; the status chip on each card
 * does the same from the keyboard. In the manual order (`filter.sort`) a card goes exactly where it is dropped, in its
 * own column too, and its Move up and Move down buttons do the same from the keyboard. Missed and skipped runs are finished but not done: they stay in the list view.
 */
export function TaskBoard({
  filter,
  statuses,
  add,
  showProject,
  selected,
  onSelect,
}: {
  filter: Omit<TaskQuery, "status" | "status_id" | "limit" | "offset">;
  statuses?: ProjectStatus[];
  /** The line that adds a task: on the first Open column, where a new task goes. */
  add?: ReactNode;
  showProject: boolean;
  /** The selected tasks while tasks are being selected to change at once; undefined otherwise. */
  selected?: ReadonlySet<number>;
  /** Must be stable: the cards are memoized. */
  onSelect?: (id: number) => void;
}) {
  useColumnKeys();
  const { changeStatus } = useTaskActions();
  const [dragged, setDragged] = useState<Task | null>(null);
  // A card dropped in another column shows there until the tasks are fetched again.
  const [move, setMove] = useState<Move | null>(null);
  const [announced, setAnnounced] = useState("");
  const { mutateAsync: moveTask } = useMoveTask();
  const toast = useToast();
  const columns = columnsOf(statuses);
  const opens = columns.find((c) => c.category === "open");

  /** Puts a card at its place, with its new status when it changes column. Stable: the cards are memoized. */
  const place = useCallback(
    async (task: Task, to: string, place: Place, change?: StatusChange) => {
      const started: Move = { task, to, place };
      setMove(started);
      try {
        const saved = await moveTask({
          id: task.id,
          place,
          change: change && { ...change, version: task.version },
        });
        if (change) toast(`Status: ${statusLabel(saved)}`);
        return true;
      } catch (err) {
        toast(describeError(err), { type: "error" });
        return false;
      } finally {
        setMove((current) => (current === started ? null : current));
      }
    },
    [moveTask, toast],
  );

  /** Move up and Move down, said aloud: the card does not say where it went. Stable, as `place`. */
  const nudge = useCallback(
    (task: Task, to: string, next: Place) => {
      setAnnounced("");
      void place(task, to, next).then((moved) => {
        if (moved) setAnnounced(`"${task.title}" moved ${"before" in next ? "up" : "down"}`);
      });
    },
    [place],
  );

  async function drop(task: Task, column: Column, next: Place | null) {
    const moves = !inColumn(task, column);
    if (refusal(task, column) || (!moves && !next)) return;
    const change = column.statusId === null ? { status: column.category } : { status_id: column.statusId };
    if (next) {
      await place(task, column.key, next, moves ? change : undefined);
      return;
    }
    setMove({ task, to: column.key });
    // changeStatus shows the toast, including why the server refused; the refetch then puts the card where it is.
    await changeStatus(task, change);
    setMove(null);
  }

  return (
    <div
      className="-mx-1 flex gap-3 overflow-x-auto px-1 pb-2"
      aria-label="Board"
      aria-keyshortcuts="j k h l x e Delete"
      data-list-keys
    >
      {columns.map((column) => (
        <BoardColumn
          key={column.key}
          column={column}
          filter={filter}
          add={column === opens && add}
          caption={statuses?.length && column.firstOfCategory ? caption(column, statuses) : null}
          showProject={showProject}
          move={move}
          dragged={dragged}
          onDrag={setDragged}
          onNudge={nudge}
          selected={selected}
          onSelect={onSelect ?? NO_SELECT}
          onDrop={(task, next) => {
            setDragged(null);
            void drop(task, column, next);
          }}
        />
      ))}
      <p role="status" className="sr-only">
        {announced}
      </p>
    </div>
  );
}
