import { queryOptions, skipToken, useMutation, useQuery, useQueryClient } from "@tanstack/react-query";
import { json, page, qs, request, send } from "../../shared/api/http";
import { keys, useInvalidateAll } from "../../shared/api/keys";
import { usePages } from "../../shared/api/usePages";
import { branchOf, treeOf } from "./tree";
import type {
  PageChanges,
  PageCreate,
  PageEvent,
  PageExcerpt,
  PageTitle,
  Place,
  TextChange,
  TrashedPage,
  WikiPage,
} from "./types";

const HISTORY_PAGE = 20;
const TRASH_PAGE = 50;

/* ---------------- queries ---------------- */

const treeQuery = (project: number) =>
  queryOptions({
    queryKey: keys.wikiTree(project),
    queryFn: ({ signal }) => json<PageTitle[]>(`/api/projects/${project}/wiki`, { signal }),
    select: treeOf,
  });
/** Every page of a project, where it is, without its text. */
export const useWikiTree = (project: number) => useQuery(treeQuery(project));

export const useWikiPage = (id: number) =>
  useQuery({
    queryKey: keys.wikiPage(id),
    queryFn: ({ signal }) => json<WikiPage>(`/api/wiki/${id}`, { signal }),
  });

/** The pages with these words, the first 50 of `total`; nothing is asked without words. */
export const useWikiSearch = (project: number, words: string) =>
  useQuery({
    queryKey: keys.wikiSearch(project, words),
    queryFn: words
      ? ({ signal }) => page<PageExcerpt>(`/api/projects/${project}/wiki/search${qs({ q: words })}`, { signal })
      : skipToken,
    placeholderData: (before) => before,
  });

/** What one change did to the text of a page. */
export const useTextChange = (id: number, event: number) =>
  useQuery({
    queryKey: keys.wikiText(id, event),
    queryFn: ({ signal }) => json<TextChange>(`/api/wiki/${id}/texts/${event}`, { signal }),
  });

/** All that happened to a page, newest first. A page is a numbered thing as a task is, and shares its history's route. */
export const usePageHistory = (id: number) =>
  usePages(keys.history(id, "page"), (offset, signal) =>
    page<PageEvent>(`/api/tasks/${id}/history${qs({ limit: HISTORY_PAGE, offset: offset || undefined })}`, { signal }),
  );

export const useTrashedPages = () =>
  usePages(keys.trashedWikiPages, (offset, signal) =>
    page<TrashedPage>(`/api/trash/pages${qs({ limit: TRASH_PAGE, offset: offset || undefined })}`, { signal }),
  );

/* ---------------- mutations ---------------- */

/** A write, done once all that is shown has been read again. */
function useWrite<V, T>(mutationFn: (value: V) => Promise<T>) {
  const invalidate = useInvalidateAll();
  return useMutation({ mutationFn, onSettled: invalidate });
}

export const useAddPage = (project: number) =>
  useWrite((data: PageCreate) => json<WikiPage>(`/api/projects/${project}/wiki`, send("POST", data)));

/** `version`: the one the change is based on; a newer stored one gives a 409. */
export const useEditPage = (id: number) =>
  useWrite(({ version, ...changes }: PageChanges & { version: number }) =>
    json<WikiPage>(`/api/wiki/${id}`, send("PATCH", { ...changes, version })),
  );

export const useMovePage = () =>
  useWrite(({ id, place }: { id: number; place: Place }) =>
    json<WikiPage>(`/api/wiki/${id}/place`, send("PUT", place)),
  );

/** Stands behind the version of a page that was read; without one, no longer. */
export const useConfirmPage = (id: number) =>
  useWrite((version: number | null) =>
    json<WikiPage>(`/api/wiki/${id}/confirmation`, version === null ? send("DELETE") : send("PUT", { version })),
  );

/** `onTrashed` runs as soon as the page is gone, before all that is shown is read again: what shows it has to leave. */
export function useTrashPage({ id, project_id }: Pick<WikiPage, "id" | "project_id">, onTrashed: () => void) {
  const client = useQueryClient();
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: (version: number) => json<WikiPage>(`/api/wiki/${id}${qs({ version })}`, send("DELETE")),
    onSuccess: () => {
      client.setQueryData<PageTitle[]>(keys.wikiTree(project_id ?? 0), (pages) => {
        const gone = pages && branchOf(treeOf(pages), id);
        return pages?.filter((p) => !gone?.includes(p.id));
      });
      onTrashed();
    },
    onSettled: invalidate,
  });
}

/** `project`: where to, for a page whose project was deleted. */
export const useRestorePage = () =>
  useWrite(({ id, project }: { id: number; project?: number }) =>
    json<WikiPage>(`/api/wiki/${id}/restore`, send("POST", { project_id: project })),
  );

export const usePurgePage = () => useWrite((id: number) => request(`/api/trash/pages/${id}`, send("DELETE")));
