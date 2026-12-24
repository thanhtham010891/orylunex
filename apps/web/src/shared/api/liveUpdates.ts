import { focusManager, queryOptions, useQuery, useQueryClient, type Query } from "@tanstack/react-query";
import { useEffect, useRef, useState, useSyncExternalStore } from "react";
import { isDragging, listenToDrags } from "../lib/dragging";
import { events, json } from "./http";
import { invalidateAll, keys } from "./keys";

/** How often the open app asks whether anything changed while nothing tells it. */
export const LIVE_EVERY_MS = 10_000;

/** And while the server tells it: only in case a ring was lost. */
export const LIVE_EVERY_WITH_STREAM_MS = 60_000;

/** At least this long between two reloads: agents at work write many times in a row. */
const RELOAD_GAP_MS = 2_000;

/** While something is going on that a reload would disturb: how often to look whether it ended. */
const LOOK_EVERY_MS = 250;

const latestQuery = queryOptions({
  queryKey: keys.latestEvent,
  queryFn: ({ signal }) => json<{ id: number }>("/api/activity/latest", { signal }),
  select: (newest) => newest.id,
});

/** The id of the newest event, as `useLiveUpdates` last read it: it changes whenever something is recorded. */
export const useLatestEvent = () => useQuery(latestQuery).data;

/** What news does not load again: the activity, which adds what is new on top, and the timeline of all tasks, too large to load every few seconds (over 1 MB for 5,000 tasks). */
const leave = ({ queryKey: [name, scope] }: Query) =>
  name === keys.activity({})[0] || (name === "timeline" && scope === "all");

/** Show more is loading: a reload would cancel it. */
const loadingMore = ({ state }: Query) => state.fetchStatus === "fetching" && !!state.fetchMeta?.fetchMore;

type Asked = (query: Query) => boolean;

/** Listens to the server while the tab is shown, and asks for what a ring may be about. While it is listening, gives which
 * queries the news need not load: the last ring asked for them, or they are loaded a little later. */
function useRings(): Asked | undefined {
  const client = useQueryClient();
  const shown = useSyncExternalStore(
    (changed) => focusManager.subscribe(changed),
    () => focusManager.isFocused(),
  );
  const [asked, setAsked] = useState<Asked>();
  useEffect(() => {
    if (!shown) return;
    const stop = new AbortController();
    // Not in the first visit's code. When it cannot be loaded, the interval remains.
    import("./changes")
      .then(({ followChanges }) => followChanges(client, (now) => setAsked(() => now), stop.signal))
      .catch(() => undefined);
    return () => {
      stop.abort();
      setAsked(undefined);
    };
  }, [shown, client]);
  return asked;
}

/**
 * While the tab is shown, asks for the newest event at every ring of the server, and at an interval in case none comes;
 * when it changed, what is on screen is loaded again, once no card is dragged, no change is on its way, no Show more is
 * loading and the reload before is done. A hidden tab listens to nothing and asks nothing. Used once, by the layout.
 */
export function useLiveUpdates() {
  const client = useQueryClient();
  const asked = useRings();
  const { data: latest } = useQuery({
    ...latestQuery,
    refetchInterval: asked ? LIVE_EVERY_WITH_STREAM_MS : LIVE_EVERY_MS,
  });
  const seen = useRef<number | undefined>(undefined);
  const loading = useRef(false);
  const loadedAt = useRef(-RELOAD_GAP_MS);

  useEffect(() => {
    return listenToDrags();
  }, []);

  useEffect(() => {
    if (latest === undefined) return;
    seen.current ??= latest;
    if (latest === seen.current) return;
    function load() {
      const own = latest === events.loaded; // this page's own change: all was loaded after it
      if (
        !own &&
        (performance.now() - loadedAt.current < RELOAD_GAP_MS ||
          loading.current ||
          isDragging() ||
          client.isMutating() ||
          client.isFetching({ predicate: loadingMore }))
      )
        return;
      window.clearInterval(timer);
      seen.current = latest;
      events.loaded = 0;
      if (own) return;
      loading.current = true;
      void invalidateAll(client, (query) => leave(query) || !!asked?.(query)).finally(() => {
        loading.current = false;
        loadedAt.current = performance.now();
      });
    }
    const timer = window.setInterval(load, LOOK_EVERY_MS);
    load();
    return () => window.clearInterval(timer);
  }, [latest, client, asked]);
}
