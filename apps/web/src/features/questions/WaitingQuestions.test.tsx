import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { keys } from "../../shared/api/keys";
import { fakeApi, renderApp } from "../../shared/test/render";
import { makeOrbit, makeOrbitCode } from "../orbit/testing";
import { TaskQuestions, WaitingQuestions } from "./WaitingQuestions";

const question = (id: number, fields: object = {}) => ({
  id,
  task: { id: 7, title: "Build the API", attachments: 0 },
  asked_by: { id: 2, name: "dev-bot", kind: "agent" },
  question: "SQL or **NoSQL**?",
  asked_at: "2026-12-10T09:00:00+00:00",
  answer: null,
  answered_at: null,
  asked_first: null,
  answered_by: null,
  ...fields,
});

describe("WaitingQuestions", () => {
  it("answers a question, which then leaves the list", async () => {
    let waiting = [question(1), question(2, { asked_by: null, question: "Deadline?" })];
    const calls = fakeApi({
      "GET /api/questions": () => ({ total: waiting.length, body: waiting }),
      "POST /api/questions/1/answer": ({ body }) => {
        waiting = waiting.slice(1);
        return { body: question(1, { ...(body as object), answered_at: "2026-12-10T10:00:00+00:00" }) };
      },
    });
    renderApp(<WaitingQuestions />);
    expect((await screen.findByText("NoSQL")).tagName).toBe("STRONG");
    expect(screen.getAllByRole("link", { name: "#7 Build the API" })[0]?.getAttribute("href")).toBe(
      "/tasks/7#comments",
    );
    expect(screen.getByText(/an assistant asked/)).toBeTruthy();

    const box = screen.getByLabelText("Answer to question 1");
    fireEvent.change(box, { target: { value: "SQL" } });
    fireEvent.keyDown(box, { key: "Enter", metaKey: true });
    await waitFor(() => expect(screen.queryByLabelText("Answer to question 1")).toBeNull());
    expect(calls.filter((c) => c.method === "POST").map((c) => c.body)).toEqual([{ answer: "SQL" }]);
  });

  it("links what the agent means: a proposal, and only the tasks of its project; and has the code of the task", async () => {
    const said = "See proposal 4, #8 and #9";
    const named = (id: number, project_id: number) => ({
      id,
      project_id,
      title: `T${id}`,
      status: "open",
      in_trash: false,
    });
    fakeApi({
      "GET /api/questions": () => ({ total: 1, body: [question(1, { question: said })] }),
      "GET /api/mentions": () => [named(7, 3), named(8, 3), named(9, 1)],
      "GET /api/projects/3/orbit": () => makeOrbit({ code: makeOrbitCode({ tasks: [7] }) }),
    });
    renderApp(<WaitingQuestions project={3} />);
    expect((await screen.findByRole("link", { name: "#8 T8" })).getAttribute("href")).toBe("/tasks/8");
    expect(screen.queryByText("T9")).toBeNull();
    expect(screen.getByRole("link", { name: "proposal 4" }).getAttribute("href")).toBe("/proposals/4");
    expect(await screen.findByText(/^git clone --branch orylunex\/task-7 /)).toBeTruthy();
  });

  it("asks before leaving with an answer that is not sent", async () => {
    fakeApi({ "GET /api/questions": () => ({ total: 1, body: [question(1)] }) });
    renderApp(<WaitingQuestions />, { route: "/waiting", path: "/waiting" });
    fireEvent.change(await screen.findByLabelText("Answer to question 1"), { target: { value: "SQL, because" } });
    fireEvent.click(screen.getByRole("link", { name: "#7 Build the API" }));
    fireEvent.click(await screen.findByRole("button", { name: "Keep editing" }));
    expect(screen.getByLabelText<HTMLTextAreaElement>("Answer to question 1").value).toBe("SQL, because");
  });

  it("keeps an answer being written when someone else answers first, and says who did", async () => {
    let waiting = [question(1), question(2, { question: "Deadline?" })];
    fakeApi({
      "GET /api/questions": () => ({ total: waiting.length, body: waiting }),
      "GET /api/questions/1": () =>
        question(1, { answer: "Use SQL", answered_by: { id: 3, name: "lead-bot", kind: "agent" } }),
    });
    const { client } = renderApp(<WaitingQuestions />);
    fireEvent.change(await screen.findByLabelText("Answer to question 1"), { target: { value: "No, because" } });
    waiting = [];
    await act(() => client.invalidateQueries({ queryKey: keys.questions }));
    expect(await screen.findByText("Answered by lead-bot")).toBeTruthy();
    expect(screen.getByText("Use SQL")).toBeTruthy();
    expect(screen.getByLabelText<HTMLTextAreaElement>("Answer to question 1").value).toBe("No, because");
    expect(screen.queryByRole("button", { name: "Answer" })).toBeNull();
    // Nothing was written under the other one: it just goes.
    expect(screen.queryByText("Deadline?")).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(await screen.findByText("Nothing waits for you")).toBeTruthy();
  });

  it("links to the files of the task, such as the plan to approve, when it has some", async () => {
    const task = { id: 8, title: "Plan approval", attachments: 2 };
    fakeApi({ "GET /api/questions": () => ({ total: 2, body: [question(1), question(2, { task })] }) });
    renderApp(<WaitingQuestions />);
    expect((await screen.findByRole("link", { name: "2 files" })).getAttribute("href")).toBe("/tasks/8#attachments");
    expect(screen.getAllByRole("link", { name: /files?$/ })).toHaveLength(1);
  });

  it("says when nothing waits, and why an answer was refused", async () => {
    fakeApi({ "GET /api/questions": () => ({ total: 0, body: [] }) });
    const { unmount } = renderApp(<WaitingQuestions />);
    expect(await screen.findByText("Nothing waits for you")).toBeTruthy();
    unmount();

    fakeApi({
      "GET /api/questions": () => ({ total: 1, body: [question(1)] }),
      "POST /api/questions/1/answer": () => ({ status: 409, body: { detail: "Question 1 is already answered" } }),
    });
    renderApp(<WaitingQuestions />);
    const answer = await screen.findByRole<HTMLButtonElement>("button", { name: "Answer" });
    expect(answer.disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Answer to question 1"), { target: { value: "x".repeat(10_001) } });
    expect(screen.getByText(/remove 1\./)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Answer to question 1"), { target: { value: "Yes" } });
    fireEvent.click(screen.getByRole("button", { name: "Answer" }));
    expect(await screen.findByText(/Could not answer/)).toBeTruthy();
  });

  it("asks only for the questions about one project, or Home", async () => {
    const calls = fakeApi({ "GET /api/questions": () => ({ total: 0, body: [] }) });
    renderApp(<WaitingQuestions project={3} />);
    expect(await screen.findByText("Nothing waits for you")).toBeTruthy();
    expect(calls.find((c) => c.path === "/api/questions")?.search.get("project")).toBe("3");
  });

  it("says which PM a question was asked first, when it went to one", async () => {
    const lead = { id: 3, name: "lead-bot", kind: "agent" };
    fakeApi({ "GET /api/questions": () => ({ total: 1, body: [question(1, { asked_first: lead })] }) });
    renderApp(<WaitingQuestions />);
    expect(await screen.findByText(/dev-bot asked lead-bot first,/)).toBeTruthy();
  });
});

describe("TaskQuestions", () => {
  it("lists the task's waiting questions, whoever they wait for, without naming the task again", async () => {
    const lead = { id: 3, name: "lead-bot", kind: "agent" };
    let waiting = [question(1, { asked_first: lead })];
    const calls = fakeApi({
      "GET /api/questions": () => ({ total: waiting.length, body: waiting }),
      "POST /api/questions/1/answer": () => {
        waiting = [];
        return question(1, { answer: "SQL", answered_at: "2026-12-10T10:00:00+00:00" });
      },
    });
    renderApp(<TaskQuestions task={7} />);
    expect(await screen.findByRole("heading", { name: "Questions" })).toBeTruthy();
    expect(screen.getByText(/dev-bot asked lead-bot first,/)).toBeTruthy();
    expect(screen.queryByRole("link", { name: "#7 Build the API" })).toBeNull();
    expect(calls[0]?.search.get("task")).toBe("7");
    fireEvent.change(screen.getByLabelText("Answer to question 1"), { target: { value: "SQL" } });
    fireEvent.click(screen.getByRole("button", { name: "Answer" }));
    // Once none waits, the panel goes.
    await waitFor(() => expect(screen.queryByRole("heading", { name: "Questions" })).toBeNull());
  });

  it("says when the task's questions could not be read", async () => {
    fakeApi({ "GET /api/questions": () => ({ status: 500, body: { detail: "boom" } }) });
    renderApp(<TaskQuestions task={7} />);
    expect(await screen.findByRole("button", { name: /Retry/ })).toBeTruthy();
  });
});
