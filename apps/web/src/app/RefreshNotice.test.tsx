import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { makeTask } from "../features/tasks/testing";
import { fakeApi, renderApp } from "../shared/test/render";
import { TaskDetailPage } from "./pages/TaskDetailPage";
import { RefreshNotice } from "./RefreshNotice";

/** A task's page that loaded once; `answer` is what the server says of the task from then on. */
async function openTask() {
  let answer: object = { body: makeTask({ id: 3, title: "Write the report" }) };
  fakeApi({
    "GET /api/projects": () => ({ body: [] }),
    "GET /api/questions": () => ({ body: [], total: 0 }),
    "GET /api/tasks/3": () => answer,
    "GET /api/tasks/3/history": () => ({ body: [], total: 0 }),
    "GET /api/tasks/3/dependencies": () => ({ body: { blocked_by: [], blocking: [] } }),
    "GET /api/tasks/3/mentions": () => ({ body: { mentions: [], mentioned_in: [] } }),
    "GET /api/tasks/3/attachments": () => ({ body: [] }),
  });
  const { client } = renderApp(
    <>
      <RefreshNotice />
      <TaskDetailPage />
    </>,
    { route: "/tasks/3", path: "/tasks/:taskId" },
  );
  const box = await screen.findByLabelText<HTMLTextAreaElement>("Comment");
  fireEvent.change(box, { target: { value: "Half a comment" } });
  return {
    answers: (next: object) => void (answer = next),
    refresh: (next: object) => {
      answer = next;
      return act(() => client.invalidateQueries());
    },
    typed: () => screen.queryByLabelText<HTMLTextAreaElement>("Comment")?.value,
  };
}

describe("a refresh that fails", () => {
  it("leaves the page and what is typed on it, says so, and Retry loads it again", async () => {
    const { answers, refresh, typed } = await openTask();
    expect(screen.queryByText("Could not refresh")).toBeNull();
    await refresh({ status: 500, body: {} });
    expect(await screen.findByText("Could not refresh")).toBeTruthy();
    expect(typed()).toBe("Half a comment");
    expect(screen.queryByText("Something went wrong")).toBeNull();

    answers({ body: makeTask({ id: 3, title: "Write the summary" }) });
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(await screen.findByRole("heading", { name: /Write the summary/ })).toBeTruthy();
    await waitFor(() => expect(screen.queryByText("Could not refresh")).toBeNull());
    expect(typed()).toBe("Half a comment");
  });

  it("replaces the page when the task is gone", async () => {
    const { refresh, typed } = await openTask();
    await refresh({ status: 404, body: {} });
    expect(await screen.findByRole("heading", { name: "Task not found" })).toBeTruthy();
    expect(typed()).toBeUndefined();
    expect(screen.queryByText("Could not refresh")).toBeNull();
  });

  it("says nothing of a session that ended: the sign-in screen does", async () => {
    const { refresh, typed } = await openTask();
    await refresh({ status: 401, body: { code: "signed_out" } });
    expect(typed()).toBe("Half a comment");
    expect(screen.queryByText("Could not refresh")).toBeNull();
  });
});
