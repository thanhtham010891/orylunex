import { useEffect, useRef } from "react";
import { useLocation } from "react-router";
import { describeError } from "../../shared/api/errors";
import type { TextFiles } from "../../shared/lib/fileLinks";
import { useTaskHistory } from "./api";
import { CommentBox } from "./CommentBox";
import { useDescribeWithTasks } from "./describeWithTasks";
import { entriesOf } from "./entries";
import { EntryRow } from "./TaskHistory";

/** What people and agents say about a page of a wiki, newest first. What happened to the page is in its own history.
 * `agents`: the ids of those a comment can call. A link to `#comments` scrolls to it. */
export function PageComments({
  page,
  files,
  agents,
}: {
  page: { id: number; project_id: number | null };
  files: TextFiles;
  agents?: number[];
}) {
  const { hash } = useLocation();
  const { items, total, isLoading, error, hasMore, more, loadingMore } = useTaskHistory(page.id, "conversation");
  const describe = useDescribeWithTasks(items, () => files);
  const anchor = useRef<HTMLElement>(null);
  useEffect(() => {
    if (hash === "#comments") anchor.current?.scrollIntoView?.({ block: "start" });
  }, [hash, isLoading]);
  return (
    <section id="comments" ref={anchor} aria-labelledby="comments-heading" className="mt-2 scroll-mt-4">
      <h2 id="comments-heading" className="mb-3 text-lg font-semibold tracking-tight">
        Comments
      </h2>
      <CommentBox taskId={page.id} files={files} agents={agents} project={page.project_id} />
      {isLoading && <div className="skeleton h-16" />}
      {error && <p className="text-danger">Could not load the comments. {describeError(error)}</p>}
      <ol className="mt-5 grid grid-cols-[minmax(0,1fr)]">
        {entriesOf(items).map((entry) => (
          <EntryRow key={entry.events.at(-1)?.id} entry={entry} describe={describe} />
        ))}
      </ol>
      {hasMore && (
        <button type="button" className="btn btn-ghost mt-1 w-full" disabled={loadingMore} onClick={more}>
          {loadingMore ? "Loading…" : `Show older (${total - items.length} more)`}
        </button>
      )}
    </section>
  );
}
