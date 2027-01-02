import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { type ReactNode, useCallback, useEffect, useState } from "react";
import { Link } from "react-router";
import { json, qs } from "../../shared/api/http";
import { keys } from "../../shared/api/keys";
import { mentionedIds } from "../../shared/lib/mentions";
import type { MentionOption } from "../../shared/ui/MentionList";
import type { Mentions } from "../../shared/ui/useOffer";
import { tasksApi } from "./api";
import { isDone, isOpen } from "./format";
import type { MentionedTask, Task } from "./types";

/** How many tasks a mention being typed offers. */
const OFFERED = 8;

/**
 * A mention of a task in a text: its number and title, linking to it. A task in the
 * trash says so; a number that names no task stays the text `#12`.
 */
export function MentionChip({ id, task }: { id: number; task?: MentionedTask }) {
  if (!task) return <span>#{id}</span>;
  const label = (
    <>
      <span className="font-mono text-[0.85em] text-muted tabular-nums">#{id}</span>{" "}
      <span className={isOpen(task) ? "" : "line-through"}>{task.title}</span>
    </>
  );
  if (task.in_trash) {
    return (
      <span className="mention text-muted" title="In the trash">
        {label}
        <span className="text-[0.85em]">(in trash)</span>
      </span>
    );
  }
  return (
    <Link to={`/tasks/${id}`} className={`mention ${isDone(task) ? "text-muted" : ""}`} title={`Task #${id}`}>
      {label}
    </Link>
  );
}

/**
 * How each `#12` of these texts (comments, questions, answers) is shown: as its task, a MentionChip. The tasks they
 * name are read at once, in one request; until they are back, and for a number that names no task, `#12` stays text.
 * `from`: the task an agent wrote the text on, which is named by `texts` too. An agent knows the tasks of its project
 * only, and may mean something else by `#4`: one of another project stays text.
 */
export function useNamedTasks(texts: string[]): (id: number, from?: number) => ReactNode {
  const ids = mentionedIds(texts);
  const { data } = useQuery({
    queryKey: keys.namedTasks(ids),
    // Here, not in tasksApi: the first visit does not load what only the task and Activity pages ask.
    queryFn: ({ signal }) => json<MentionedTask[]>(`/api/mentions${qs({ id: ids })}`, { signal }),
    enabled: ids.length > 0,
    // More texts loaded (Show more) ask again: the chips shown stay meanwhile.
    placeholderData: keepPreviousData,
  });
  return useCallback(
    (id: number, from?: number) => {
      const find = (wanted: number) => data?.find((t) => t.id === wanted);
      const task = find(id);
      const known = from === undefined || task?.project_id === find(from)?.project_id;
      return <MentionChip id={id} task={known ? task : undefined} />;
    },
    [data],
  );
}

/** What a description being written offers once `#` and a word are typed: the task of that number, then the tasks
 * whose title or description holds the word, the most recently changed first. */
export function useMentionOptions(): Mentions {
  const [typed, setTyped] = useState<string | null>(null);
  const [query, setQuery] = useState<string | null>(null);
  useEffect(() => {
    const timer = setTimeout(() => setQuery(typed), 150);
    return () => clearTimeout(timer);
  }, [typed]);
  const number = query && /^[1-9][0-9]{0,14}$/.test(query) ? Number(query) : null;
  const byNumber = useQuery({
    queryKey: keys.task(number ?? 0),
    queryFn: () => tasksApi.get(number ?? 0),
    enabled: number !== null,
    retry: false,
  });
  const search = { q: query ?? "", sort: "updated_at", order: "desc", limit: OFFERED } as const;
  const found = useQuery({
    queryKey: keys.tasks(search),
    queryFn: ({ signal }) => tasksApi.list(search, signal),
    enabled: Boolean(query),
  });
  const option = (t: Task): MentionOption => ({ id: t.id, title: t.title, detail: t.project?.name });
  const exact = number !== null && byNumber.data && !byNumber.data.deleted_at ? [option(byNumber.data)] : [];
  const others = (found.data?.items ?? []).filter((t) => t.id !== number).map(option);
  // Only what was found for the text typed now, once all of it is back: Enter must not write a task found for an
  // earlier text (#1 while #12 is typed), nor one whose row is about to move.
  const settled = typed !== null && typed === query && !byNumber.isFetching && !found.isFetching;
  return { options: settled ? [...exact, ...others].slice(0, OFFERED) : [], onQuery: setTyped };
}
