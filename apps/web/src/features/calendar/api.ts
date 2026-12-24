import { useMutation, useQuery } from "@tanstack/react-query";
import { keys, useInvalidateAll } from "../../shared/api/keys";
import { type Task, tasksApi } from "../tasks";
import { movedDates } from "./month";

/** Tasks asked for at a time (the API's largest page), and the most a month shows. */
const PAGE = 200;
export const MAX_SHOWN = 1000;

/** The tasks due from `from` to `to`, in due order, up to MAX_SHOWN; `total` counts them all. */
export const useCalendarTasks = (project: number | "none" | undefined, from: string, to: string) =>
  useQuery({
    queryKey: keys.calendar(project, from, to),
    queryFn: async ({ signal }) => {
      const tasks: Task[] = [];
      let total = 0;
      do {
        const page = await tasksApi.list(
          { project, due_from: from, due_to: to, sort: "due", limit: PAGE, offset: tasks.length || undefined },
          signal,
        );
        if (tasks.length === 0) total = page.total; // only the first page is counted
        tasks.push(...page.items);
        if (page.items.length === 0) break;
      } while (tasks.length < Math.min(total, MAX_SHOWN));
      return { tasks: tasks.slice(0, MAX_SHOWN), total };
    },
    // The month before stays on screen while the next one loads.
    placeholderData: (prev) => prev,
  });

/** Moves a task to be due on another day; its start date moves by as many days. */
export function useMoveDue() {
  const invalidate = useInvalidateAll();
  return useMutation({
    mutationFn: ({ task, to }: { task: Pick<Task, "id" | "version" | "start_date"> & { due: string }; to: string }) =>
      tasksApi.update(task.id, task.version, movedDates(task, to)),
    onSettled: invalidate,
  });
}
