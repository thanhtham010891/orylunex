import type { ReactNode } from "react";

/**
 * The width of pages of text and forms: longer lines are hard to follow. They start at the left like the task views,
 * which use the whole width (TaskListPage), so headings stay in place from page to page.
 */
export function Readable({ children }: { children: ReactNode }) {
  return <div className="max-w-[1020px]">{children}</div>;
}

/**
 * The width of a task's or a schedule's page (its panels beside its properties) and of the Activity page (the activity
 * beside the people): as wide as the task list.
 */
export function Wide({ children }: { children: ReactNode }) {
  return <div className="max-w-[1400px]">{children}</div>;
}
