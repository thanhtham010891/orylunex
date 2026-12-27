import { useEffect, useRef } from "react";
import { useLocation } from "react-router";
import type { TextFiles } from "../../shared/lib/fileLinks";
import { ActivityTimeline } from "../../shared/ui/ActivityTimeline";
import { Section } from "../../shared/ui/Feedback";
import type { Task } from "../tasks";
import { useTaskHistory } from "./api";
import { CommentBox } from "./CommentBox";
import { useDescribeWithTasks } from "./describeWithTasks";

/**
 * The conversation of a task, newest first: the comments of the people and of the agents, and the agents' questions
 * with the answers. `files`: those of the task, which a comment can name and show. `agents`: the ids of those it can
 * call. A link to `#comments` scrolls to it.
 */
export function Comments({ task, files, agents }: { task: Pick<Task, "id">; files?: TextFiles; agents?: number[] }) {
  const conversation = useTaskHistory(task.id, "conversation");
  const describeEvent = useDescribeWithTasks(conversation.items, files && (() => files));
  // Among comments, "Commented" above each says nothing; a question and an answer still say what they are.
  const describeIt = (event: Parameters<typeof describeEvent>[0]) => {
    const described = describeEvent(event);
    return event.type === "commented" ? { ...described, lines: [] } : described;
  };
  const { hash } = useLocation();
  const anchor = useRef<HTMLDivElement>(null);
  // Again once the conversation is loaded: what is above it may have grown meanwhile.
  const loading = conversation.isLoading;
  useEffect(() => {
    if (hash === "#comments") anchor.current?.scrollIntoView?.({ block: "start" });
  }, [hash, loading]);
  return (
    // Not clipped: the icons of the timeline sit on the border of the card.
    <div id="comments" ref={anchor} className="scroll-mt-4 [&>section]:overflow-visible">
      <Section
        id="comments-heading"
        icon="message"
        title="Comments"
        count={conversation.total || undefined}
        bodyClassName="px-4 py-4"
      >
        <CommentBox taskId={task.id} files={files} agents={agents} />
        <ActivityTimeline boxed history={conversation} describe={describeIt} empty="No comments yet." />
      </Section>
    </div>
  );
}
