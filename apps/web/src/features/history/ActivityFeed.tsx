import { useEffect, useRef } from "react";
import { ActivityDays } from "./ActivityDays";
import { useActivityFeed } from "./api";
import { type FilesOf, useDescribeWithTasks } from "./describeWithTasks";
import type { ActivityFilters } from "./types";

/**
 * What happened to every task, newest first, by day, each run of events under the task it is about. When `latest` (the
 * id of the newest event, followed by the page) changes, the events that came since are added on top. `filesOf`: how the files of a task are shown
 * where an event names them.
 */
export function ActivityFeed({
  filters,
  latest,
  filesOf,
}: {
  filters: ActivityFilters;
  latest?: number;
  filesOf?: FilesOf;
}) {
  const feed = useActivityFeed(filters);
  const { catchUp } = feed;
  const describeIt = useDescribeWithTasks(feed.items, filesOf);
  const seen = useRef(latest);
  useEffect(() => {
    if (latest === undefined || latest === seen.current) return;
    const first = seen.current === undefined;
    seen.current = latest;
    if (!first) void catchUp();
  }, [latest, catchUp]);
  return (
    <ActivityDays history={feed} describe={describeIt} empty={filters.kind ? "Nothing of this kind yet." : undefined} />
  );
}
