import { useEffect, useRef, useState } from "react";
import { useLocation } from "react-router";
import { describeError } from "../../shared/api/errors";
import type { TextFiles } from "../../shared/lib/fileLinks";
import { formatDateTime, plural } from "../../shared/lib/format";
import { formatWhen } from "../../shared/lib/when";
import { byWhom } from "../../shared/ui/ActivityTimeline";
import { Avatar } from "../../shared/ui/Avatar";
import { Collapsible } from "../../shared/ui/Collapsible";
import type { Task } from "../tasks";
import { useTaskHistory } from "./api";
import { CommentBox, type Recorder } from "./CommentBox";
import type { Told } from "./describe";
import { type FilesOf, useDescribeWithTasks } from "./describeWithTasks";
import { type Entry, entriesOf } from "./entries";
import type { TaskEvent } from "./types";

/**
 * The history of a task, newest first: what the people and the agents said, and between that, small, who had it and how
 * far it was. Each other edit shows with "All changes". `files`: those of the task, which a comment can name and show.
 * `agents`: the ids of those it can call. `recorder`: what records a comment. A link to `#comments` or `#activity` scrolls to it, the second with all changes.
 */
export function TaskHistory({
  task,
  files,
  filesOf,
  agents,
  recorder,
}: {
  task: Pick<Task, "id"> & Partial<Pick<Task, "project_id">>;
  files?: TextFiles;
  filesOf?: FilesOf;
  agents?: number[];
  recorder?: Recorder;
}) {
  const { hash, key } = useLocation();
  const [from, setFrom] = useState("");
  const [all, setAll] = useState(false);
  if (from !== `${key}${hash}`) {
    setFrom(`${key}${hash}`);
    if (hash === "#activity") setAll(true);
    else if (hash === "#comments") setAll(false);
  }
  const history = useTaskHistory(task.id, all ? "all" : "story");
  const describe = useDescribeWithTasks(history.items, files ? () => files : filesOf);
  const anchor = useRef<HTMLElement>(null);
  // Again once it is loaded: what is above it may have grown meanwhile.
  const { isLoading, error, hasMore, loadingMore, items } = history;
  useEffect(() => {
    if (hash === "#comments" || hash === "#activity") anchor.current?.scrollIntoView?.({ block: "start" });
  }, [hash, isLoading]);

  const choice = (text: string, chosen: boolean) => (
    <button
      type="button"
      aria-pressed={all === chosen}
      onClick={() => setAll(chosen)}
      className="btn btn-sm aria-[pressed=false]:border-transparent aria-[pressed=false]:bg-transparent aria-[pressed=false]:text-muted aria-[pressed=false]:shadow-none"
    >
      {text}
    </button>
  );
  return (
    <section id="comments" ref={anchor} aria-labelledby="history-heading" className="mt-2 scroll-mt-4">
      <div className="mb-3 flex flex-wrap items-center justify-between gap-2">
        <h2 id="history-heading" className="text-lg font-semibold tracking-tight">
          History
        </h2>
        <div role="group" aria-label="Show" className="flex gap-1">
          {choice("Conversation", false)}
          {choice("All changes", true)}
        </div>
      </div>
      <CommentBox taskId={task.id} files={files} agents={agents} recorder={recorder} project={task.project_id} />
      {isLoading && <div className="skeleton h-16" />}
      {error && <p className="text-danger">Could not load the history. {describeError(error)}</p>}
      <ol className="mt-5 grid grid-cols-[minmax(0,1fr)]">
        {entriesOf(items).map((entry) => (
          <EntryRow key={entry.events.at(-1)?.id} entry={entry} describe={describe} />
        ))}
      </ol>
      {hasMore && (
        <button type="button" className="btn btn-ghost mt-1 w-full" disabled={loadingMore} onClick={history.more}>
          {loadingMore ? "Loading…" : `Show older (${history.total - items.length} more)`}
        </button>
      )}
    </section>
  );
}

export function EntryRow({ entry, describe }: { entry: Entry; describe: (event: TaskEvent) => Told }) {
  const { kind, events } = entry;
  const [event] = events;
  const by = byWhom(event) ?? "Somebody";
  const time = (
    <time dateTime={event.created_at} title={formatDateTime(event.created_at)}>
      {formatWhen(event.created_at)}
    </time>
  );
  const { lines, above, body } = describe(event);
  const small = kind === "change";
  return (
    <li
      data-event-type={event.type}
      className={`relative grid grid-cols-[28px_minmax(0,1fr)] gap-3 before:absolute before:bottom-0.5 before:left-[13.5px] before:w-px before:bg-line last:before:hidden ${small ? "pb-3.5 before:top-7" : "pb-6 before:top-8"}`}
    >
      {small ? (
        <span aria-hidden className="m-auto mt-2.5 size-2 rounded-full bg-line-strong" />
      ) : (
        <Avatar name={by} person={event.actor?.kind === "human"} />
      )}
      {small ? (
        <p className="min-w-0 pt-1 text-[13px] [overflow-wrap:anywhere] text-muted">
          <b className="font-medium text-fg-2">{by}</b>{" "}
          {lines.map((line, i) => (
            <span key={i}>
              {i > 0 && ", "}
              {line}
            </span>
          ))}{" "}
          · {time}
        </p>
      ) : kind === "notes" ? (
        <details className="min-w-0 rounded-lg bg-surface-2 px-3 py-1.5 text-[13px]">
          <summary className="cursor-pointer font-medium text-fg-2 hover:text-fg">
            {plural(events.length, "note")} of {by} for its next session
          </summary>
          <div className="mt-2 grid gap-3 pb-1">
            {events.map((note) => (
              <div key={note.id} className="md-quiet">
                <p className="text-xs text-muted">{formatWhen(note.created_at)}</p>
                {describe(note).body}
              </div>
            ))}
          </div>
        </details>
      ) : (
        <div className="min-w-0">
          <p className="flex min-h-7 flex-wrap items-baseline gap-x-2 pt-0.5">
            <b className="font-semibold">{by}</b>
            <span className="text-[13px] text-muted">
              {lines}, {time}
            </span>
          </p>
          {above && (
            <div className="my-2 border-l-2 border-line-strong pl-3 [&_.md]:text-fg-2">
              <Collapsible lines={2}>{above}</Collapsible>
            </div>
          )}
          <div className="[&_.md]:text-[15px]">{body}</div>
        </div>
      )}
    </li>
  );
}
