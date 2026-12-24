import { notifyManager, useQueryClient } from "@tanstack/react-query";
import { useCallback, useSyncExternalStore } from "react";
import { isOutdated, retryFailed } from "../shared/api/refresh";

/** One quiet line while something on screen could not be refreshed: the page keeps what it last loaded. */
export function RefreshNotice() {
  const client = useQueryClient();
  const cache = client.getQueryCache();
  const outdated = useSyncExternalStore(
    // Batched: a query can be added to the cache while another component renders.
    useCallback((changed: () => void) => cache.subscribe(notifyManager.batchCalls(changed)), [cache]),
    () => cache.findAll({ type: "active", predicate: isOutdated }).length > 0,
  );
  return (
    // Always there: a live region must exist before what it announces. It takes no room, so nothing moves while typing.
    <div role="status" className="sticky top-2 z-30 flex h-0 justify-center">
      {outdated && (
        <p className="flex h-8 shrink-0 items-center gap-2 rounded-lg border border-line bg-surface px-3 text-xs text-fg-2 shadow-md">
          Could not refresh
          <button
            type="button"
            className="cursor-pointer font-medium text-primary hover:underline"
            onClick={() => void retryFailed(client)}
          >
            Retry
          </button>
        </p>
      )}
    </div>
  );
}
