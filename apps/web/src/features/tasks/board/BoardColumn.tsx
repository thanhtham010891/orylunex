import { Fragment, type ReactNode, useRef, useState, type DragEvent } from "react";
import { Link, useSearchParams } from "react-router";
import { QueryError } from "../../../shared/ui/Feedback";
import { Icon } from "../../../shared/ui/Icon";
import { TASK_PAGE, useTaskPages } from "../api";
import { ColorDot, STATUS_ICON } from "../Chips";
import { ShowMore } from "../../../shared/ui/ShowMore";
import type { Place, Task, TaskQuery } from "../types";
import { BoardCard } from "./BoardCard";
import {
  columnQuery,
  DONE_LIMIT,
  DRAG_TYPE,
  EMPTY,
  placeAt,
  refusal,
  withMove,
  type Column,
  type Move,
} from "./columns";

/** One column of the board: its heading, its cards loaded page by page, and a drop target: for other columns' cards,
 * and in the manual order for its own, which then go between two cards. */
export function BoardColumn({
  column,
  filter,
  add,
  caption,
  showProject,
  move,
  dragged,
  onDrag,
  onNudge,
  selected,
  onSelect,
  onDrop,
}: {
  column: Column;
  filter: TaskQuery;
  /** Above the cards. */
  add: ReactNode;
  /** The category, above the first project status of each category. */
  caption: string | null;
  showProject: boolean;
  move: Move | null;
  /** The card being dragged, from any column. */
  dragged: Task | null;
  /** Must be stable: the cards are memoized. */
  onDrag: (task: Task | null) => void;
  /** Move up or Move down on a card of the column `to`. Must be stable too. */
  onNudge: (task: Task, to: string, place: Place) => void;
  selected: ReadonlySet<number> | undefined;
  onSelect: (id: number) => void;
  /** `place` is where the card goes in the manual order; null when the order is another, or nothing is next to it. */
  onDrop: (task: Task, place: Place | null) => void;
}) {
  const done = column.category === "done";
  const list = useTaskPages(columnQuery(filter, column), done ? DONE_LIMIT : TASK_PAGE);
  const { cards, count } = withMove(column, list.tasks, list.total, move);
  const [params] = useSearchParams();
  const [over, setOver] = useState(false);
  // Done shows the most recently finished first, whatever the order.
  const ordered = filter.sort === "manual" && !done;
  const ul = useRef<HTMLUListElement>(null);
  const [gap, setGap] = useState<number | null>(null);
  const refused = dragged ? refusal(dragged, column) : null;
  const accepts = dragged !== null && !refused;

  /** The list view of this column, with the same search and filters. */
  function listHref() {
    const next = new URLSearchParams(params);
    next.delete("view");
    if (column.statusId === null) next.set("status", column.category);
    else next.set("status_id", String(column.statusId));
    return `?${next}`;
  }

  /** The gap between two cards under the pointer, as the index of the card below it. */
  function gapAt(y: number): number {
    const items = [...(ul.current?.querySelectorAll("li[data-id]") ?? [])];
    const below = items.findIndex((item) => {
      const { top, height } = item.getBoundingClientRect();
      return y < top + height / 2;
    });
    return below < 0 ? items.length : below;
  }

  function leave() {
    setOver(false);
    setGap(null);
  }

  function allow(e: DragEvent) {
    if (!accepts || !e.dataTransfer.types.includes(DRAG_TYPE)) return;
    e.preventDefault();
    e.dataTransfer.dropEffect = "move";
    setOver(true);
    if (ordered) setGap(gapAt(e.clientY));
  }

  const target = ordered && dragged && gap !== null && placeAt(cards, gap, dragged) ? gap : null;

  return (
    <section
      aria-label={column.label}
      title={refused ?? undefined}
      onDragEnter={allow}
      onDragOver={allow}
      onDragLeave={(e) => {
        // A drag event's relatedTarget is the element entered, or null.
        if (!e.currentTarget.contains(e.relatedTarget as Node | null)) leave();
      }}
      onDrop={(e) => {
        e.preventDefault();
        leave();
        if (dragged && e.dataTransfer.getData(DRAG_TYPE) === String(dragged.id))
          onDrop(dragged, ordered ? placeAt(cards, gapAt(e.clientY), dragged) : null);
      }}
      className={`flex min-h-40 min-w-60 flex-1 flex-col rounded-xl border bg-surface-2/50 p-2 transition-colors ${
        over ? "border-primary bg-primary-soft/40" : "border-line"
      } ${refused ? "opacity-50" : ""}`}
    >
      <p aria-hidden className="h-4 px-1 text-[11px] font-medium tracking-wide text-muted uppercase">
        {caption}
      </p>
      <h2 className="mb-2 flex items-center gap-1.5 px-1 pt-0.5 text-[13px] font-semibold text-fg">
        {column.color ? (
          <ColorDot color={column.color} className="size-2.5" />
        ) : (
          <Icon name={STATUS_ICON[column.category]} className="size-3.5 text-muted" />
        )}
        <span className="truncate">{column.label}</span>
        <span className="font-normal text-muted tabular-nums">{count}</span>
      </h2>
      {add}
      {list.isLoading ? (
        <div className="h-20 animate-pulse rounded-lg bg-surface-2" />
      ) : list.error ? (
        <QueryError error={list.error} what="Tasks" compact />
      ) : cards.length === 0 ? (
        <p className="px-1 py-6 text-center text-xs text-muted">{EMPTY[column.category]}</p>
      ) : (
        <ul ref={ul} className="flex flex-col gap-2" aria-label={`${column.label} tasks`}>
          {cards.map((t, i) => (
            <Fragment key={t.id}>
              {target === i && <DropLine />}
              <BoardCard
                task={t}
                showProject={showProject}
                pending={move?.task.id === t.id}
                onDrag={onDrag}
                column={ordered ? column.key : null}
                above={cards[i - 1]?.id ?? null}
                below={cards[i + 1]?.id ?? null}
                onNudge={onNudge}
                selected={selected?.has(t.id)}
                onSelect={onSelect}
                // The column names the card's status: a project's status, or Home's, whose statuses are the categories.
                quietStatus={column.statusId !== null || filter.project === "none"}
              />
            </Fragment>
          ))}
          {target === cards.length && <DropLine />}
        </ul>
      )}
      {done && list.hasMore ? (
        <p className="mt-2 px-1 text-xs text-muted">
          Most recently done shown.{" "}
          <Link to={listHref()} className="text-primary hover:underline">
            See all in the list
          </Link>
        </p>
      ) : (
        <ShowMore list={list} shown={list.tasks.length} className="mt-2" />
      )}
    </section>
  );
}

/** Where the dragged card will go. It takes no room, so the cards do not jump under the pointer. */
function DropLine() {
  return <li aria-hidden data-testid="drop-line" className="-my-[5px] h-0.5 rounded-full bg-primary" />;
}
