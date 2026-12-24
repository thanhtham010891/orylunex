/** Under a list loaded page by page: how much of it is shown, and a button for the next items. `what` names them on
 * the button when a page has more than one such list. */
export function ShowMore({
  list,
  shown,
  what,
  className = "",
}: {
  list: { total: number; hasMore: boolean; more: () => void; loadingMore: boolean };
  shown: number;
  what?: string;
  className?: string;
}) {
  if (!list.hasMore) return null;
  return (
    <div className={`flex flex-wrap items-center justify-center gap-3 text-[13px] text-muted ${className}`}>
      <span role="status">
        Showing {shown} of {list.total}
      </span>
      <button type="button" className="btn" disabled={list.loadingMore} onClick={list.more}>
        {list.loadingMore ? "Loading…" : what ? `Show more ${what}` : "Show more"}
      </button>
    </div>
  );
}
