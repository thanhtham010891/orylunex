import type { Page } from "../../shared/api/http";
import type { Task } from "./types";

/** The most tasks the server returns at once. */
const MOST = 200;

/** Tasks read ahead in one refetch of a list, from `offset` on, by the signal of that refetch. */
const readAhead = new WeakMap<AbortSignal, { offset: number; shown: number; tasks: Task[] }>();

/**
 * One page of a list. A list on screen is fetched again page by page, each after the other; so the first page of a
 * refetch asks for all the `shown` tasks at once (`MOST` at a time), and the next pages come from that answer. They
 * then show one state of the database too. What is read ahead belongs to one refetch: another one, or Show more, has
 * another signal. A retry has the same, and goes on from the page that failed.
 */
export async function taskPage(
  { offset, size, shown, signal }: { offset: number; size: number; shown: number; signal: AbortSignal },
  fetchTasks: (offset: number, limit: number) => Promise<Page<Task>>,
): Promise<Page<Task>> {
  if (offset === 0) readAhead.delete(signal);
  const ahead = readAhead.get(signal);
  const at = ahead ? offset - ahead.offset : 0;
  // The total is counted on the first page only.
  if (ahead && at < ahead.tasks.length) return { items: ahead.tasks.slice(at, at + size), total: 0 };
  const left = offset === 0 ? shown : (ahead?.shown ?? 0) - offset;
  if (left <= size) return fetchTasks(offset, size);
  // Whole pages, so that each one is cut from a single answer.
  const { items, total } = await fetchTasks(offset, Math.min(left, Math.floor(MOST / size) * size));
  readAhead.set(signal, { offset, shown, tasks: items });
  return { items: items.slice(0, size), total };
}
