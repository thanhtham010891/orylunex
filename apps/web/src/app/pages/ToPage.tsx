import { Navigate, useLocation } from "react-router";
import { usePageNamed } from "../../features/tasks";
import { ApiError } from "../../shared/api/http";
import { wikiHref } from "../../shared/lib/wikiHref";
import { NotFound, QueryError, SkeletonList } from "../../shared/ui/Feedback";

/** Whether the server refused a task because its number is that of a page. */
export const isPage = (error: unknown) => error instanceof ApiError && error.code === "is_page";

/** At the address of a task, a page of a wiki: goes to where it is read. */
export function ToPage({ id }: { id: number }) {
  const { hash } = useLocation();
  const { data, error } = usePageNamed(id);
  const page = data?.[0];
  if (error) return <QueryError error={error} what="Page" id={id} />;
  if (!data) return <SkeletonList count={3} />;
  if (!page || page.in_trash || page.project_id === null)
    return <NotFound title="Page not found" message={`Page #${id} is in the trash, or was deleted.`} />;
  return <Navigate to={{ pathname: wikiHref(page.project_id, id), hash }} replace />;
}
