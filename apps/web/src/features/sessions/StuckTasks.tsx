import { Link } from "react-router";
import { blockingError } from "../../shared/api/refresh";
import { formatDateTime } from "../../shared/lib/format";
import { useKept } from "../../shared/lib/useKept";
import type { InboxSource } from "../../shared/ui/Inbox";
import { AskPane } from "../../shared/ui/AskPane";
import { type StuckTask, useStuckTasks } from "./api";

/** On Waiting for you: the tasks the agents are stuck on, and those they were stuck on since the page was opened. */
export function useStuckItems(project: number | "none"): InboxSource {
  const { data, error, isLoading } = useStuckTasks(project);
  return {
    what: "Stuck tasks",
    isLoading,
    error: blockingError(error, data),
    items: useKept(data?.map((s) => ({ ...s, id: s.task.id }))).map(({ item, gone }) => ({
      key: `stuck-${item.id}`,
      kind: "Stuck",
      icon: "alert",
      alarm: true,
      at: item.since,
      title: item.task.title,
      gone,
      pane: <Stuck stuck={item} gone={gone} />,
    })),
  };
}

function Stuck({ stuck: { task, actor, reason, since }, gone }: { stuck: StuckTask; gone: boolean }) {
  const labelId = `stuck-${task.id}`;
  return (
    <AskPane
      labelledBy={labelId}
      titleId={labelId}
      title={task.title}
      by={actor.name}
      line={
        <>
          <span className={gone ? "" : "font-semibold text-warning"}>
            {actor.name} {gone ? "was" : "is"} stuck on #{task.id}
          </span>
          , {formatDateTime(since)}
        </>
      }
      answers={
        <p className="flex flex-wrap items-center justify-end gap-3">
          {gone && (
            <span role="status" className="text-[13px] font-medium text-fg-2">
              It is not stuck any more
            </span>
          )}
          <Link to={`/tasks/${task.id}#comments`} className={gone ? "btn" : "btn btn-primary"}>
            Open the task
          </Link>
        </p>
      }
    >
      <p className="text-[15px] break-words">
        {reason ?? "The agents cannot go on with it. Write a comment on the task, or change it, and they try again."}
      </p>
    </AskPane>
  );
}
