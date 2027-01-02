import { useState } from "react";
import { useIsAdmin } from "../../features/account";
import { useOrbitItems } from "../../features/orbit";
import { useProjects } from "../../features/projects";
import { useProposalItems } from "../../features/proposals";
import { NotifyButton, useQuestionItems } from "../../features/questions";
import { useStuckItems } from "../../features/sessions";
import { plural } from "../../shared/lib/format";
import { EmptyState, PageHeader, QueryError, SkeletonList } from "../../shared/ui/Feedback";
import { Inbox } from "../../shared/ui/Inbox";
import { useScope } from "./scope";

export function WaitingPage() {
  const { project, crumbs } = useScope("Waiting for you");
  return <Waiting key={project} project={project ?? "none"} crumbs={crumbs} />;
}

type Scope = ReturnType<typeof useScope>;

function Waiting({ project, crumbs }: { project: number | "none"; crumbs: Scope["crumbs"] }) {
  const of = useProjects().data?.find((p) => p.id === project);
  const [read, setRead] = useState(false);
  const [order, setOrder] = useState<string[]>([]);
  const sources = [
    useProposalItems(project, of),
    useOrbitItems(project, useIsAdmin()),
    useStuckItems(project),
    useQuestionItems(project),
  ];
  // Once they are read they stay, also when one that failed is asked again: an answer may be half written.
  const reading = sources.some((s) => s.isLoading) && !read;
  if (!reading && !read) setRead(true);
  // The longest waiting first; those that come later go below, whenever they were asked: nothing moves under a pointer.
  const all = reading ? [] : sources.flatMap((s) => s.items);
  const fresh = all.filter((i) => !order.includes(i.key)).sort((a, b) => a.at.localeCompare(b.at));
  if (fresh.length) setOrder([...order, ...fresh.map((i) => i.key)]);
  const items = [...order.flatMap((key) => all.find((i) => i.key === key) ?? []), ...fresh];
  const more = sources.reduce((n, s) => n + (s.more ?? 0), 0);
  const waiting = items.filter((i) => !i.gone).length + more;
  const failed = sources.filter((s) => !!s.error);
  return (
    <>
      <PageHeader
        title="Waiting for you"
        crumbs={crumbs}
        subtitle={
          !items.length || reading
            ? undefined
            : waiting
              ? `${plural(waiting, "thing")}. The team goes on with the rest meanwhile.`
              : "Nothing waits for you"
        }
        actions={<NotifyButton />}
      />
      <div className="grid grid-cols-[minmax(0,1fr)] gap-3">
        {failed.map(({ what, error }) => (
          <QueryError key={what} error={error} what={what} compact />
        ))}
        {reading ? (
          <SkeletonList count={2} />
        ) : items.length ? (
          <Inbox items={items} below={sources.map((s) => s.below && <div key={s.what}>{s.below}</div>)} />
        ) : (
          !failed.length && (
            <EmptyState
              icon="message"
              title={project === "none" ? "Nothing waits here" : "Nothing waits for you"}
              message={
                project === "none"
                  ? "What waits in a project is on its own page. The number beside a project in the sidebar says how much."
                  : "When an agent needs a decision, its question or its proposal shows here. So does a task it is stuck on."
              }
            />
          )
        )}
      </div>
    </>
  );
}
