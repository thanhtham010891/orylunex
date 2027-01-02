import { Link } from "react-router";
import { wikiHref } from "../../shared/lib/wikiHref";
import { EmptyState } from "../../shared/ui/Feedback";
import { Icon } from "../../shared/ui/Icon";

const WHERE = [
  ["Brief", "What we want, and the rules."],
  ["Task", "Work under way, and what is still discussed."],
  ["Repository", "The code, and what only its developers need."],
  ["Wiki", "How things are now, and what was learned."],
];

/** A wiki without a page: what it is for. */
export const EmptyWiki = ({ project }: { project: number }) => (
  <EmptyState
    icon="book"
    title="Nothing in the wiki yet"
    message="What people and agents who join the project should know."
    action={
      <>
        <Link to={wikiHref(project, "new")} className="btn btn-primary">
          <Icon name="plus" className="size-4" />
          New page
        </Link>
        <dl
          aria-label="What belongs where"
          className="mt-8 grid grid-cols-[auto_minmax(0,1fr)] gap-x-4 gap-y-1.5 text-left text-[13px]"
        >
          {WHERE.map(([name, what]) => (
            <div key={name} className="contents">
              <dt className="font-medium">{name}</dt>
              <dd className="text-fg-2">{what}</dd>
            </div>
          ))}
        </dl>
      </>
    }
  />
);
