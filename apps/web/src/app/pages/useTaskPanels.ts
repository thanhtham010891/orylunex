import { useQueryClient } from "@tanstack/react-query";
import { useEffect } from "react";
import { attachmentsQuery } from "../../features/attachments";
import { taskHistoryQuery } from "../../features/history";
import { taskProposalsQuery } from "../../features/proposals";
import { taskQuestionsQuery } from "../../features/questions";
import { taskMentionsQuery } from "../../features/tasks";

/**
 * Starts what the panels of a task's page read along with the task: they show once it is here, but need only its id. Not
 * the links: a run of a schedule has none to ask for, and only the task says whether it is one.
 */
export function useTaskPanels(id: number) {
  const client = useQueryClient();
  useEffect(() => {
    void client.prefetchInfiniteQuery(taskHistoryQuery(id, "conversation"));
    void client.prefetchInfiniteQuery(taskHistoryQuery(id, "changes"));
    void client.prefetchQuery(taskProposalsQuery(id));
    void client.prefetchQuery(taskQuestionsQuery(id));
    void client.prefetchQuery(taskMentionsQuery(id));
    void client.prefetchQuery(attachmentsQuery(id));
  }, [client, id]);
}
