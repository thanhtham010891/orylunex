import { fireEvent, screen, waitFor } from "@testing-library/react";
import { it } from "vitest";
import { fakeApi, renderApp } from "../../../shared/test/render";
import { profiler, report } from "../../../shared/test/profile";
import type { ProjectStatus, StatusCategory } from "../../projects";
import { makeTask } from "../testing";
import { TaskBoard } from "./TaskBoard";

// The most columns a project can have: 12 statuses, 11 of them unfinished with a first page of 50 out of 200, and Done
// with 30.
const CATEGORIES: StatusCategory[] = ["open", "open", "open", "open", "in_progress", "in_progress", "in_progress"];
const statuses: ProjectStatus[] = [
  ...CATEGORIES.map((category, i) => ({ id: i + 1, name: `S${i + 1}`, color: "blue" as const, category, position: i })),
  ...[8, 9, 10, 11].map((id, i) => ({
    id,
    name: `S${id}`,
    color: "amber" as const,
    category: "pending" as const,
    position: i,
  })),
  { id: 12, name: "Done", color: "green", category: "done", position: 0 },
];
const tasks = statuses.flatMap((s) =>
  Array.from({ length: s.category === "done" ? 30 : 200 }, (_, i) =>
    makeTask({
      id: s.id * 1000 + i,
      title: `Task ${s.id}-${i}`,
      status: s.category,
      project_id: 1,
      status_id: s.id,
      status_info: { id: s.id, name: s.name, color: s.color, category: s.category },
      tags: i % 3 ? [] : ["web"],
    }),
  ),
);

it("profiles the board of 12 statuses", async () => {
  fakeApi({
    "GET /api/tasks": ({ search }) => {
      const items = tasks.filter((t) => t.status_id === Number(search.get("status_id")));
      return { body: items.slice(0, Number(search.get("limit"))), total: items.length };
    },
  });
  const p = profiler("board");
  renderApp(p.wrap(<TaskBoard filter={{ project: 1 }} statuses={statuses} showProject={false} />));
  await waitFor(() => screen.getByText("Task 11-49"), { timeout: 20_000 });
  await waitFor(() => screen.getByText("Task 12-29"));
  report("board 12 statuses, 580 cards", "mount until loaded", p.take());
  const card = screen.getByText("Task 1-0").closest("li");
  if (!card) throw new Error("no card");
  const transfer = { setData: () => undefined, getData: () => "", types: [], effectAllowed: "all" };
  report(
    "board 12 statuses, 580 cards",
    "drag start",
    await p.measure(() => fireEvent.dragStart(card, { dataTransfer: transfer })),
  );
  report("board 12 statuses, 580 cards", "drag end", await p.measure(() => fireEvent.dragEnd(card)));
}, 60_000);
