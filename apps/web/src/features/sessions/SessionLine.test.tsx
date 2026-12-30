import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fakeApi, renderApp } from "../../shared/test/render";
import { SESSIONS_EVERY_MS } from "./api";
import { ActorSessions, TaskSessionLine } from "./SessionLine";
import { SessionSteps } from "./SessionSteps";

const session = (fields: object = {}) => ({
  id: "s1",
  actor_id: 2,
  project_id: 1,
  task_id: 7,
  step: "work",
  state: "running",
  heard: true,
  minutes: 12,
  seen_at: "2026-12-10T09:00:00+00:00",
  doing: null,
  ...fields,
});

afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
});

describe("TaskSessionLine", () => {
  it("says what the session of the task does, and nothing for another task or agent", async () => {
    const calls = fakeApi({ "GET /api/team/sessions": () => [session(), session({ task_id: 8, minutes: 3 })] });
    renderApp(
      <>
        <TaskSessionLine task={7} assignee={2} />
        <TaskSessionLine task={8} assignee={3} />
        <TaskSessionLine task={9} assignee={2} />
      </>,
    );
    expect(await screen.findByText("Working for 12 min")).toBeTruthy();
    expect(document.querySelectorAll("p")).toHaveLength(1);
    expect(calls).toHaveLength(1);
  });

  it("says when it is stuck, and when nothing was heard of it", async () => {
    fakeApi({
      "GET /api/team/sessions": () => [session({ state: "stuck" }), session({ task_id: 8, heard: false })],
    });
    renderApp(
      <>
        <TaskSessionLine task={7} assignee={2} />
        <TaskSessionLine task={8} assignee={2} />
      </>,
    );
    expect(await screen.findByText("Working: stuck, needs you")).toBeTruthy();
    expect(screen.getByText(/Working: not heard of since/)).toBeTruthy();
  });

  it("says why it is stuck, which is no step of its own", async () => {
    const text = "The agent's session fails each time.";
    const doing = { at: "2026-12-10T09:00:00+00:00", state: "failed", text };
    const calls = fakeApi({ "GET /api/team/sessions": () => [session({ state: "stuck", doing })] });
    renderApp(
      <>
        <TaskSessionLine task={7} assignee={2} />
        <SessionSteps task={7} assignee={2} />
      </>,
    );
    expect(await screen.findByText(text)).toBeTruthy();
    expect(screen.queryByRole("heading")).toBeNull();
    expect(calls).toHaveLength(1);
  });

  it("takes a command that failed for no reason", async () => {
    const doing = { at: "2026-12-10T09:00:00+00:00", state: "failed", text: "$ npm test" };
    fakeApi({ "GET /api/team/sessions": () => [session({ state: "stuck", doing })] });
    renderApp(<TaskSessionLine task={7} assignee={2} />);
    expect(await screen.findByText("Working: stuck, needs you")).toBeTruthy();
    expect(screen.queryByText("$ npm test")).toBeNull();
  });

  it("shows the newest step, but not of a session nobody hears of", async () => {
    const doing = { at: "2026-12-10T09:00:00+00:00", state: "running", text: "$ npm test" };
    fakeApi({
      "GET /api/team/sessions": () => [
        session({ doing }),
        session({ id: "s2", task_id: 8, heard: false, doing: { ...doing, text: "$ old" } }),
      ],
    });
    renderApp(
      <>
        <TaskSessionLine task={7} assignee={2} step />
        <TaskSessionLine task={8} assignee={2} step />
      </>,
    );
    expect(await screen.findByText("$ npm test")).toBeTruthy();
    expect(screen.queryByText("$ old")).toBeNull();
  });

  it("follows what happens without an event, and goes when it cannot be read", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let answer: unknown = [session()];
    fakeApi({ "GET /api/team/sessions": () => answer });
    renderApp(<TaskSessionLine task={7} assignee={2} />);
    await screen.findByText("Working for 12 min");
    answer = [session({ state: "stuck" })];
    await act(() => vi.advanceTimersByTimeAsync(SESSIONS_EVERY_MS));
    expect(await screen.findByText("Working: stuck, needs you")).toBeTruthy();
    answer = { status: 500, body: { detail: "No" } };
    await act(() => vi.advanceTimersByTimeAsync(SESSIONS_EVERY_MS));
    expect(screen.queryByText(/Working/)).toBeNull();
  });
});

describe("SessionSteps", () => {
  const step = (text: string, state = "done") => ({ at: "2026-12-10T09:00:00+00:00", state, text });
  const shown = () => screen.getAllByRole("listitem").map((li) => li.textContent.replace(/^\d+:\d+( [AP]M)?/, ""));

  it("lists the last steps, the newest first, and the older ones when asked", async () => {
    const steps = [...Array.from({ length: 8 }, (_, n) => step(`$ ${n}`)), step("Edit a.py", "failed")];
    fakeApi({
      "GET /api/team/sessions": () => [session()],
      "GET /api/team/sessions/s1/steps": () => [...steps, step("$ npm test", "running")],
    });
    renderApp(<SessionSteps task={7} assignee={2} />);
    expect(await screen.findByRole("heading", { name: /Agent at work/ })).toBeTruthy();
    expect(shown()).toEqual(["$ npm testRunning", "Edit a.pyFailed", "$ 7", "$ 6", "$ 5", "$ 4", "$ 3", "$ 2"]);
    fireEvent.click(screen.getByRole("button", { name: "Show all 10" }));
    expect(shown()).toHaveLength(10);
  });

  it.each([{ heard: false }, { state: "stuck" }])("does not say that a session is at work when %o", async (fields) => {
    fakeApi({
      "GET /api/team/sessions": () => [session(fields)],
      "GET /api/team/sessions/s1/steps": () => [step("$ npm test", "running")],
    });
    renderApp(<SessionSteps task={7} assignee={2} />);
    expect(await screen.findByRole("heading", { name: /Last steps of the agent/ })).toBeTruthy();
    expect(shown()).toEqual(["$ npm testNot finished"]);
  });

  it("goes when the steps can no longer be read", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let answer: unknown = [step("$ npm test")];
    fakeApi({
      "GET /api/team/sessions": () => [session()],
      "GET /api/team/sessions/s1/steps": () => answer,
    });
    renderApp(<SessionSteps task={7} assignee={2} />);
    await screen.findByText("$ npm test");
    answer = { status: 500, body: { detail: "No" } };
    await act(() => vi.advanceTimersByTimeAsync(SESSIONS_EVERY_MS * 2));
    expect(screen.queryByText("$ npm test")).toBeNull();
  });

  it("shows nothing without a session, nor before its first step", async () => {
    const calls = fakeApi({
      "GET /api/team/sessions": () => [session()],
      "GET /api/team/sessions/s1/steps": () => [],
    });
    renderApp(
      <>
        <SessionSteps task={7} assignee={2} />
        <SessionSteps task={8} assignee={2} />
      </>,
    );
    await waitFor(() => expect(calls).toHaveLength(2));
    expect(screen.queryByRole("heading")).toBeNull();
  });
});

describe("ActorSessions", () => {
  it("names each task, and the PM's work without one", async () => {
    fakeApi({
      "GET /api/team/sessions": () => [
        session(),
        session({ task_id: null, step: "lead", minutes: 1 }),
        session({ project_id: 5, task_id: 9 }),
      ],
    });
    renderApp(<ActorSessions actor={2} name="dev-bot" project={1} />);
    expect(await screen.findByText("Working #7 for 12 min")).toBeTruthy();
    expect(screen.getByText("Leading for 1 min")).toBeTruthy();
    expect(screen.queryByText(/#9/)).toBeNull();
  });
});
