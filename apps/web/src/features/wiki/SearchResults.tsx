import { Link } from "react-router";
import { describeError } from "../../shared/api/errors";
import { blockingError } from "../../shared/api/refresh";
import { plural } from "../../shared/lib/format";
import { wikiHref } from "../../shared/lib/wikiHref";
import { useWikiSearch } from "./api";
import type { Tree } from "./tree";
import { Marked, plainLine } from "./words";

/** The pages with these words, in place of the tree; first the one of this number, when it is one (`12` or `#12`). */
export function SearchResults({
  project,
  tree,
  typed,
  current,
  onClear,
}: {
  project: number;
  tree: Tree;
  typed: string;
  current?: number;
  onClear: () => void;
}) {
  const words = typed.replace(/^#(?=\d)/, "");
  const { data, error, isPlaceholderData } = useWikiSearch(project, words);
  const failed = blockingError(error, data);
  const byNumber = /^\d+$/.test(words) ? tree.page(Number(words)) : undefined;
  const found = (data?.items ?? []).filter((p) => p.id !== byNumber?.id);
  const pages = byNumber ? [{ ...byNumber, excerpt: "" }, ...found] : found;
  const total = (data?.total ?? 0) + (byNumber && found.length === data?.items.length ? 1 : 0);
  if (failed) return <p className="px-2.5 text-[13px] text-danger">Could not search. {describeError(failed)}</p>;
  if (!data) return <div className="skeleton mx-2.5 h-10" />;
  return (
    <div className={isPlaceholderData ? "opacity-60" : undefined}>
      <p role="status" className="px-2.5 pb-1.5 text-xs text-muted">
        {!pages.length
          ? `No page has “${typed}”.`
          : total > pages.length
            ? `The first ${pages.length} of ${total} pages`
            : plural(pages.length, "page")}
      </p>
      {pages.length ? (
        <ul aria-label="Pages found" className="grid gap-0.5">
          {pages.map((p) => (
            <li key={p.id}>
              <Link
                to={wikiHref(project, p.id)}
                aria-current={p.id === current ? "page" : undefined}
                className="block rounded-lg px-2.5 py-1.5 text-[13px] hover:bg-surface-2 aria-[current=page]:bg-primary-soft"
              >
                <b className="block font-medium break-words text-fg">
                  <Marked text={p.title} words={words} />
                </b>
                <span className="line-clamp-2 text-xs break-words text-muted">
                  <Marked text={plainLine(p.excerpt)} words={words} />
                </span>
              </Link>
            </li>
          ))}
        </ul>
      ) : (
        <button type="button" className="btn btn-sm ml-2.5" onClick={onClear}>
          Show all pages
        </button>
      )}
    </div>
  );
}
