import { type ReactNode, useState } from "react";
import { Link, useLocation, useNavigate } from "react-router";
import type { TextFiles } from "../../shared/lib/fileLinks";
import { plural } from "../../shared/lib/format";
import { wikiHref } from "../../shared/lib/wikiHref";
import { Section } from "../../shared/ui/Section";
import { TabbedSection } from "../../shared/ui/TabbedSection";
import { useInlineEdit } from "../../shared/ui/useInlineEdit";
import { PageHead } from "./PageHead";
import { PageHistory } from "./PageHistory";
import { PageText } from "./PageText";
import type { Tree } from "./tree";
import type { WikiPage } from "./types";
import { plainLine } from "./words";

/** One page of a wiki: its text, files and history in tabs, then the pages inside it. `files`: those its text can name;
 * `notice` (a line at its top), `attachments`, `proposals`, `comments`: from the features that have them. */
export function PageView({
  page,
  project,
  tree,
  files,
  notice,
  attachments,
  proposals,
  comments,
}: {
  page: WikiPage;
  project: number;
  tree: Tree;
  files?: TextFiles;
  notice: ReactNode;
  attachments: ReactNode;
  proposals: ReactNode;
  comments: ReactNode;
}) {
  const edit = useInlineEdit();
  // A new order among them has no event: the tree, which is asked again and again, knows it.
  const order = tree.below(page.id).map((p) => p.id);
  const inside = [...page.below].sort((a, b) => order.indexOf(a.id) - order.indexOf(b.id));
  const [draft, setDraft] = useState<string>();
  const location = useLocation();
  const navigate = useNavigate();

  /** An old text goes into the editor of the first tab, where the person reads it and saves it. */
  function restore(text: string) {
    setDraft(text);
    edit.open();
    void navigate({ pathname: location.pathname, hash: "#text" }, { replace: true });
  }
  function close() {
    setDraft(undefined);
    edit.close();
  }

  return (
    <>
      <PageHead page={page} project={project} tree={tree} notice={notice} />
      <div className="flex min-w-0 flex-col gap-4">
        <TabbedSection
          label="Page"
          tabs={[
            {
              id: "text",
              icon: "file",
              title: "Text",
              content: <PageText page={page} files={files} edit={{ ...edit, close }} draft={draft} />,
            },
            { id: "attachments", icon: "paperclip", title: "Attachments", content: attachments },
            {
              id: "history",
              icon: "rotate",
              title: "History",
              content: <PageHistory page={page} restore={edit.editing ? null : restore} />,
            },
          ]}
        />
        {proposals}
        {page.below.length > 0 && (
          <Section
            id="pages-inside"
            icon="layers"
            title="Pages inside"
            count={page.below.length}
            bodyClassName="divide-y divide-line"
          >
            {inside.map((p) => (
              <Link
                key={p.id}
                to={wikiHref(project, p.id)}
                className="group flex items-baseline gap-3 px-4 py-2.5 hover:bg-surface-2"
              >
                <span className="font-mono text-xs text-muted tabular-nums">#{p.id}</span>
                <span className="min-w-0 flex-1">
                  <span className="block truncate text-sm font-medium group-hover:text-primary">{p.title}</span>
                  <span className="block truncate text-xs text-muted empty:hidden">
                    {plainLine(p.excerpt) || (tree.below(p.id).length > 0 && plural(tree.below(p.id).length, "page"))}
                  </span>
                </span>
              </Link>
            ))}
          </Section>
        )}
        {comments}
      </div>
    </>
  );
}
