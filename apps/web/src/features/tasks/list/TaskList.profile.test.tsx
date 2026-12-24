import { fireEvent, screen, waitFor } from "@testing-library/react";
import { it } from "vitest";
import { fakeApi, renderApp } from "../../../shared/test/render";
import { profiler, report } from "../../../shared/test/profile";
import { makeTask } from "../testing";
import type { Task } from "../types";
import { TaskViews } from "./TaskViews";

// 200 rows at once, more than a page (TASK_PAGE): what four clicks on "Show more" load.
const tasks = Array.from({ length: 200 }, (_, i) =>
  makeTask({ id: i + 1, title: `Task ${i + 1}`, tags: i % 3 ? [] : ["web"], due: i % 2 ? "2026-12-20" : null }),
);

it("profiles the list of 200 rows", async () => {
  let order = tasks;
  fakeApi({
    "GET /api/tasks": () => ({ body: order, total: 450 }),
    "PATCH /api/tasks/1": () => ({ ...tasks[0], status: "done", version: 2 }),
    "GET /api/projects": () => [],
  });
  const p = profiler("list");
  renderApp(p.wrap(<TaskViews project={undefined} newTaskHref="/tasks/new" where="" />));
  await waitFor(() => screen.getByText("Task 200"), { timeout: 20_000 });
  report("list, 200 rows", "mount until loaded", p.take());
  const search = screen.getByRole("searchbox");
  report(
    "list, 200 rows",
    "one key in the search box",
    await p.measure(() => fireEvent.change(search, { target: { value: "T" } })),
  );
  // Finished, it goes last, and every other row moves up by one.
  order = [...tasks.slice(1), ...tasks.slice(0, 1).map((t): Task => ({ ...t, status: "done", version: 2 }))];
  report(
    "list, 200 rows",
    "tick the first task, until the new order is shown",
    await p.measure(async () => {
      fireEvent.click(screen.getByRole("button", { name: 'Mark "Task 1" as done' }));
      await waitFor(() => screen.getByRole("button", { name: 'Mark "Task 1" as open' }));
    }),
  );
}, 60_000);
