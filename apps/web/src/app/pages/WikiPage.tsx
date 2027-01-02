import { type ReactNode, useLayoutEffect } from "react";
import { Link, Navigate, useLocation, useOutletContext, useParams, useSearchParams } from "react-router";
import { useAgentsToCall } from "../../features/agents";
import { AttachmentPanel, useTextFiles } from "../../features/attachments";
import { PageComments } from "../../features/history";
import { useProjects } from "../../features/projects";
import { EmptyWiki, NewPage, PageView, pathTo, useWikiPage, useWikiTree, WikiSide } from "../../features/wiki";
import { ApiError } from "../../shared/api/http";
import { blockingError } from "../../shared/api/refresh";
import { useDocumentTitle } from "../../shared/lib/useDocumentTitle";
import { useMediaQuery } from "../../shared/lib/useMediaQuery";
import { wikiHref } from "../../shared/lib/wikiHref";
import { Breadcrumbs, type Crumb, PageHeader, QueryError, SkeletonList } from "../../shared/ui/Feedback";
import { Icon } from "../../shared/ui/Icon";
import { useFoldedSidebar } from "../useFoldedSidebar";
import { projectCrumbs } from "./crumbs";
import { TakesFiles } from "./TakesFiles";
import { ToPage } from "./ToPage";

type Tree = NonNullable<ReturnType<typeof useWikiTree>["data"]>;

/** The wiki of a project: its pages in a tree, and beside it one of them, or the form of a new one (`new`). On a phone
 * they take turns: the address without a page is the tree. */
export function WikiPage() {
  const params = useParams();
  const project = Number(params.projectId);
  const { data: tree, error } = useWikiTree(project);
  // The project of a page that was restored to another one is gone: the page says where it is now.
  if (blockingError(error, tree) && Number(params.pageId)) return <ToPage id={Number(params.pageId)} />;
  if (blockingError(error, tree)) return <QueryError error={error} what="Project" id={project} />;
  if (!tree) return <SkeletonList />;
  return <Wiki key={project} project={project} tree={tree} at={params.pageId} />;
}

function Wiki({ project, tree, at }: { project: number; tree: Tree; at?: string }) {
  const [inside] = useSearchParams();
  const both = useMediaQuery("(min-width: 768px)");
  const [folded, fold] = useFoldedSidebar("orylunex-wiki");
  const makeRoom = useOutletContext<(classes: string) => void>();
  const first = tree.below(null)[0];
  const empty = !first;
  const room = empty ? "" : folded ? "lg:pl-10" : "lg:pl-[272px]";
  useLayoutEffect(() => {
    makeRoom(room);
    return () => makeRoom("");
  }, [makeRoom, room]);
  const id = at === undefined || at === "new" ? undefined : Number(at);
  useDocumentTitle(at === "new" ? "New page" : ((id ? tree.page(id)?.title : undefined) ?? "Wiki"));
  const crumbs = useProjectCrumbs(project);

  if (at === undefined && first && both) return <Navigate to={wikiHref(project, first.id)} replace />;
  if (at === undefined && empty)
    return (
      <>
        <PageHeader title="Wiki" crumbs={crumbs({ label: "Wiki" })} />
        <EmptyWiki project={project} />
      </>
    );
  const above = id === undefined ? [] : pathTo(tree, id).map((p) => ({ label: p.title, to: wikiHref(project, p.id) }));
  return (
    <>
      <div className="flex items-start justify-between gap-3">
        <Breadcrumbs items={crumbs({ label: "Wiki", to: at && wikiHref(project) }, ...above)} />
        {at !== undefined && !empty && (
          <Link to={wikiHref(project)} className="btn btn-sm shrink-0 md:hidden">
            <Icon name="list" className="size-3.5" />
            All pages
          </Link>
        )}
      </div>
      <div
        className={
          empty ? "" : "grid grid-cols-[minmax(0,1fr)] items-start gap-6 md:max-lg:grid-cols-[272px_minmax(0,1fr)]"
        }
      >
        {!empty && (
          <WikiSide
            project={project}
            tree={tree}
            current={id}
            folded={folded}
            onFold={fold}
            className={at === undefined ? "" : "max-md:hidden"}
          />
        )}
        <div className="min-w-0">
          {at === "new" ? (
            <>
              <h1 className="mb-6 text-[22px] leading-tight font-semibold tracking-tight">New page</h1>
              <NewPage key={inside.get("in")} project={project} tree={tree} inside={Number(inside.get("in")) || null} />
            </>
          ) : (
            id !== undefined && <Shown key={id} id={id} project={project} tree={tree} />
          )}
        </div>
      </div>
    </>
  );
}

function useProjectCrumbs(id: number): (...pages: Crumb[]) => Crumb[] {
  const project = useProjects().data?.find((p) => p.id === id);
  return (...pages) => (project ? projectCrumbs(project, ...pages) : pages);
}

/** One page. By page: an editor, a comment or uploads of one never go on to the next. */
function Shown({ id, project, tree }: { id: number; project: number; tree: Tree }): ReactNode {
  const { data: page, error } = useWikiPage(id);
  const { hash } = useLocation();
  const agents = useAgentsToCall(project, undefined);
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
  return (
    <TakesFiles>
      <PageView
        page={page}
        project={project}
        tree={tree}
        files={writing}
        attachments={<AttachmentPanel taskId={id} />}
        comments={<PageComments page={page} files={commenting} agents={agents} />}
      />
    </TakesFiles>
  );
}
