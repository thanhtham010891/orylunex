import type { ComponentProps, ReactNode } from "react";
import { Navigate, useLocation, useNavigate } from "react-router";
import { useAgentsToCall } from "../../features/agents";
import { AttachmentPanel, useTextFiles } from "../../features/attachments";
import { PageComments } from "../../features/history";
import { useProjects } from "../../features/projects";
import { TaskProposalLine, TaskProposals } from "../../features/proposals";
import { PageView, useWikiPage } from "../../features/wiki";
import { ApiError } from "../../shared/api/http";
import { blockingError } from "../../shared/api/refresh";
import { wikiHref } from "../../shared/lib/wikiHref";
import { QueryError, SkeletonList } from "../../shared/ui/Feedback";
import { TakesFiles } from "./TakesFiles";
import { ToPage } from "./ToPage";

/** One page. By page: an editor, a comment or uploads of one never go on to the next. */
export function ShownPage({
  id,
  project,
  tree,
}: {
  id: number;
  project: number;
  tree: ComponentProps<typeof PageView>["tree"];
}): ReactNode {
  const { data: page, error } = useWikiPage(id);
  const { hash } = useLocation();
  const navigate = useNavigate();
  const agents = useAgentsToCall(project, undefined);
  const of = useProjects().data?.find((p) => p.id === project);
  // Apart, so that each text says and waits for its own uploads only.
  const writing = useTextFiles(id);
  const commenting = useTextFiles(id);
  // In the trash, or gone: said as at the address of a task.
  if (blockingError(error, page) && error instanceof ApiError && error.status === 404) return <ToPage id={id} />;
  if (blockingError(error, page)) return <QueryError error={error} what="Page" id={id} />;
  if (!page) return <SkeletonList count={3} />;
  // An address written by hand.
  if (page.project_id !== null && page.project_id !== project)
    return <Navigate to={{ pathname: wikiHref(page.project_id, id), hash }} replace />;
  /** A page that was agreed to go to the trash is left for the one above it, as when it is deleted. */
  function leave({ tool, pages: [top] }: { tool: string; pages: { id: number }[] }) {
    if (tool === "trash_page" && top)
      void navigate(wikiHref(project, tree.page(top.id)?.parent_id ?? undefined), { replace: true });
  }
  return (
    <TakesFiles>
      <PageView
        page={page}
        project={project}
        tree={tree}
        files={writing}
        notice={<TaskProposalLine task={id} />}
        attachments={<AttachmentPanel taskId={id} />}
        proposals={<TaskProposals task={id} of={of} onApplied={leave} />}
        comments={<PageComments page={page} files={commenting} agents={agents} />}
      />
    </TakesFiles>
  );
}
