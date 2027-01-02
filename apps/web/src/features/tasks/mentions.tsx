import { keepPreviousData, useQuery } from "@tanstack/react-query";
import { type ReactNode, useCallback, useEffect, useState } from "react";
import { Link } from "react-router";
import { json, page as readPage, qs } from "../../shared/api/http";
import { keys } from "../../shared/api/keys";
import { mentionedIds } from "../../shared/lib/mentions";
import { wikiHref } from "../../shared/lib/wikiHref";
import type { MentionOption } from "../../shared/ui/MentionList";
import type { Mentions } from "../../shared/ui/useOffer";
import { tasksApi, useTaskMentions } from "./api";
import { isDone, isOpen } from "./format";
import type { MentionedPage, MentionedTask, Task } from "./types";

/** How many tasks a mention being typed offers. */
const OFFERED = 8;
/** At most this many of them pages of the project's wiki. */
const OFFERED_PAGES = 3;

type Mentioned = MentionedTask | MentionedPage;
const isPage = (named: Mentioned): named is MentionedPage => !("status" in named);

/**
 * A mention of a task or of a page in a text: its number and title, linking to it. One in the
 * trash says so; a number that names neither stays the text `#12`.
 */
export function MentionChip({ id, task }: { id: number; task?: Mentioned }) {
  if (!task) return <span>#{id}</span>;
  const page = isPage(task);
  const label = (
    <>
      <span className="shrink-0 font-mono text-[0.85em] text-muted tabular-nums">#{id}</span>{" "}
      <span className={page || isOpen(task) ? "" : "line-through"}>{task.title}</span>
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
    <Link
      to={page && task.project_id !== null ? wikiHref(task.project_id, id) : `/tasks/${id}`}
      className={`mention ${!page && isDone(task) ? "text-muted" : ""}`}
      title={`${page ? "Page" : "Task"} #${id}`}
    >
      {label}
    </Link>
  );
}

/** How each `#12` in the saved text of task or page `id` is shown. */
export function useMentionsOf(id: number): (named: number) => ReactNode {
  const { data } = useTaskMentions(id);
  return (named) => (
    <MentionChip id={named} task={[...(data?.mentions ?? []), ...(data?.pages ?? [])].find((t) => t.id === named)} />
  );
}

/** The tasks of these numbers, and the pages among those that name none. */
async function readNamed(ids: number[], signal: AbortSignal): Promise<Mentioned[]> {
  const tasks = await json<MentionedTask[]>(`/api/mentions${qs({ id: ids })}`, { signal });
  const others = ids.filter((id) => !tasks.some((t) => t.id === id));
  const pages = others.length
    ? await json<MentionedPage[]>(`/api/mentions/pages${qs({ id: others })}`, { signal })
    : [];
  return [...tasks, ...pages];
}

/**
 * How each `#12` of these texts (comments, questions, answers) is shown: as its task or page, a MentionChip. Those they
 * name are read at once; until they are back, and for a number that names nothing, `#12` stays text.
 * `from`: the task an agent wrote the text on, which is named by `texts` too. An agent knows the tasks of its project
 * only, and may mean something else by `#4`: one of another project stays text.
 */
export function useNamedTasks(texts: string[]): (id: number, from?: number) => ReactNode {
  const ids = mentionedIds(texts);
  const { data } = useQuery({
    queryKey: keys.namedTasks(ids),
    // Here, not in tasksApi: the first visit does not load what only the task and Activity pages ask.
    queryFn: ({ signal }) => readNamed(ids, signal),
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

/** What a number names when it is a page's: where it is, and whether in the trash; an empty list when it is none. */
export const usePageNamed = (id: number | null) =>
  useQuery({
    queryKey: keys.namedPages([id ?? 0]),
    queryFn: () => json<MentionedPage[]>(`/api/mentions/pages${qs({ id: id ?? 0 })}`),
    enabled: id !== null,
  });

/** What a description being written offers once `#` and a word are typed: the task or page of that number, then the tasks
 * whose title or description holds the word, the most recently changed first, and the pages of `project` that do. */
export function useMentionOptions(project?: number | null): Mentions {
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
  const numberedPage = usePageNamed(number);
  const foundPages = useQuery({
    queryKey: keys.wikiSearch(project ?? 0, query ?? ""),
    queryFn: ({ signal }) =>
      readPage<MentionOption>(`/api/projects/${project}/wiki/search${qs({ q: query })}`, { signal }),
    enabled: Boolean(query && project),
  });
  const option = (t: Task): MentionOption => ({ id: t.id, title: t.title, detail: t.project?.name });
  const exact = number !== null && byNumber.data && !byNumber.data.deleted_at ? [option(byNumber.data)] : [];
  const pageOption = ({ id, title }: MentionOption): MentionOption => ({ id, title, detail: "Wiki" });
  const exactPage = (numberedPage.data ?? []).filter((p) => !p.in_trash).map(pageOption);
  const pages = (foundPages.data?.items ?? []).filter((p) => p.id !== number).slice(0, OFFERED_PAGES);
  const others = (found.data?.items ?? []).filter((t) => t.id !== number).map(option);
  const first = [...exact, ...exactPage];
  const room = OFFERED - first.length - pages.length;
  // Only what was found for the text typed now, once all of it is back: Enter must not write a task found for an
  // earlier text (#1 while #12 is typed), nor one whose row is about to move.
  const settled =
    typed !== null && typed === query && ![byNumber, found, numberedPage, foundPages].some((q) => q.isFetching);
  return { options: settled ? [...first, ...others.slice(0, room), ...pages.map(pageOption)] : [], onQuery: setTyped };
}
