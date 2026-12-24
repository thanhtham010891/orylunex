import { LIMITS } from "../../../shared/api/limits";
import { INVALID_TAG } from "../../../shared/lib/format";
import type { TagCount, Task } from "../types";

/** What the API would refuse in the tags to add and to remove, or "". */
export function tagsProblem(added: string[], removed: string[]): string {
  // A tag to remove may be digits only: one may have been stored before that was refused.
  if (added.some((t) => INVALID_TAG.test(t)) || removed.some((t) => /[\s#]/.test(t)))
    return 'A tag has no spaces or "#", and is not only digits.';
  if (added.length > LIMITS.tags || removed.length > LIMITS.tags)
    return `At most ${LIMITS.tags} tags to add and ${LIMITS.tags} to remove.`;
  const long = [...added, ...removed].find((t) => t.length > LIMITS.tagLength);
  if (long) return `A tag has at most ${LIMITS.tagLength} characters: ${long} has ${long.length}.`;
  const both = added.find((t) => removed.includes(t));
  return both ? `${both} cannot be both added and removed.` : "";
}

/** The tags of these tasks, with how many of them have each: the most common first. */
export function tagsOf(tasks: Task[]): TagCount[] {
  const counts = new Map<string, number>();
  for (const t of tasks) for (const tag of t.tags) counts.set(tag, (counts.get(tag) ?? 0) + 1);
  return [...counts]
    .map(([name, n]) => ({ name, tasks: n }))
    .sort((a, b) => b.tasks - a.tasks || a.name.localeCompare(b.name));
}
