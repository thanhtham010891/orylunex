import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Link } from "react-router";
import { afterEach, describe, expect, it, vi } from "vitest";
import { fakeApi, renderApp } from "../../shared/test/render";
import { makeTask } from "../tasks/testing";
import type { Recorder } from "./CommentBox";
import { TaskHistory } from "./TaskHistory";

const at = { task_id: 1, created_at: "2026-12-10T00:00:00+00:00", via: "assistant" };

afterEach(() => void vi.useRealTimers());

describe("TaskHistory", () => {
  it("previews a comment in markdown, and offers the tasks a # names", async () => {
    fakeApi({
      "GET /api/tasks/1/history": () => ({ total: 0, body: [] }),
      "GET /api/tasks": ({ search }) => ({
        body: search.get("q") === "rep" ? [makeTask({ id: 12, title: "Write the report" })] : [],
        total: 1,
      }),
    });
    renderApp(<TaskHistory task={{ id: 1 }} />);
    const box = screen.getByLabelText<HTMLTextAreaElement>("Comment");
    fireEvent.change(box, { target: { value: "See **this**", selectionStart: 12 } });
    fireEvent.click(screen.getByRole("tab", { name: "Preview" }));
    expect((await screen.findByText("this")).tagName).toBe("STRONG");
    fireEvent.click(screen.getByRole("tab", { name: "Write" }));

    fireEvent.change(box, { target: { value: "After #rep", selectionStart: 10 } });
    const offered = await screen.findByRole("option", { name: /Write the report/ });
    fireEvent.click(offered);
    expect(box.value).toBe("After #12 ");
  });

  it("offers the agents of the project by name once @ is typed, and writes the number of the one chosen", async () => {
    fakeApi({
      "GET /api/tasks/1/history": () => ({ total: 0, body: [] }),
      "GET /api/actors": () => [
        { id: 1, name: "You", kind: "human" },
        { id: 2, name: "site-pm", kind: "agent" },
        { id: 3, name: "Site-dev", kind: "agent" },
        { id: 4, name: "site-other", kind: "agent" },
        { id: 12, name: "site-3", kind: "agent" },
      ],
    });
    renderApp(<TaskHistory task={{ id: 1 }} agents={[2, 12, 3]} />);
    const box = screen.getByLabelText<HTMLTextAreaElement>("Comment");
    const type = (value: string) => fireEvent.change(box, { target: { value, selectionStart: value.length } });
    const offered = () => screen.queryAllByRole("option").map((o) => o.textContent);
    type("Hi @");
    await waitFor(() => expect(offered()).toEqual(["@2site-pm", "@12site-3", "@3Site-dev"]));
    expect(screen.getByRole("listbox", { name: "Agents to call" })).toBeTruthy();
    type("Hi @3"); // the agent of that number before one named so
    expect(offered()).toEqual(["@3Site-dev", "@12site-3"]);
    type("me@site");
    expect(offered()).toEqual([]);
    type("Hi @site-d");
    fireEvent.keyDown(box, { key: "Enter", keyCode: 229 }); // it ends a word being composed
    expect(box.value).toBe("Hi @site-d");
    fireEvent.keyDown(box, { key: "Enter" });
    expect(box.value).toBe("Hi @3 ");
    expect(offered()).toEqual([]);
  });

  it("asks before leaving with a comment that is not sent", async () => {
    fakeApi({ "GET /api/tasks/1/history": () => ({ total: 0, body: [] }) });
    const page = (
      <>
        <Link to="/activity">Activity</Link>
        <TaskHistory task={{ id: 1 }} />
      </>
    );
    renderApp(page, { route: "/tasks/1", path: "/tasks/1" });
    fireEvent.change(screen.getByLabelText("Comment"), { target: { value: "Half a thought" } });
    fireEvent.click(screen.getByRole("link", { name: "Activity" }));
    fireEvent.click(await screen.findByRole("button", { name: "Keep editing" }));
    expect(screen.getByLabelText<HTMLTextAreaElement>("Comment").value).toBe("Half a thought");
    fireEvent.change(screen.getByLabelText("Comment"), { target: { value: " " } });
    fireEvent.click(screen.getByRole("link", { name: "Activity" }));
    expect((await screen.findByTestId("landed")).textContent).toBe("/activity");
  });

  it("takes what is recorded at the caret, and sends nothing meanwhile", async () => {
    vi.useFakeTimers({ toFake: ["Date"] });
    const calls = fakeApi({ "GET /api/tasks/1/history": () => ({ total: 0, body: [] }) });
    let box: Parameters<Recorder>[0] | undefined;
    const recorder: Recorder = (given) => {
      box = given;
      return <p>Records</p>;
    };
    renderApp(<TaskHistory task={{ id: 1 }} recorder={recorder} />);
    expect(screen.getByText("Records")).toBeTruthy();
    const comment = screen.getByLabelText<HTMLTextAreaElement>("Comment");
    fireEvent.change(comment, { target: { value: "Before\n\nafter" } });
    comment.setSelectionRange(6, 6);
    act(() => box?.onBusy(true));
    fireEvent.keyDown(comment, { key: "Enter", ctrlKey: true });
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Comment" }).disabled).toBe(true);
    const said = box?.write("Said");
    expect(comment.value).toBe("Before\n\nafter"); // somebody is typing
    vi.advanceTimersByTime(1_000);
    await act(async () => said);
    expect(comment.value).toBe("Before\n\nSaid\n\nafter");
    expect(document.activeElement).toBe(comment);
    comment.setSelectionRange(0, 0);
    vi.advanceTimersByTime(1_000);
    screen.getByText("Conversation").focus(); // elsewhere: the focus stays there
    await act(async () => box?.write("First")); // after the line of the caret, which stays whole
    expect(comment.value).toBe("Before\n\nFirst\n\nSaid\n\nafter");
    expect(document.activeElement).toBe(screen.getByText("Conversation"));
    expect(calls.some((c) => c.method === "POST")).toBe(false);
  });

  it("shows a task a comment names as that task, all of them read at once", async () => {
    const said = (id: number, body: string) => ({ ...at, id, actor: null, type: "commented", changes: { body } });
    const calls = fakeApi({
      "GET /api/tasks/1/history": () => ({ total: 2, body: [said(2, "Blocked by #7"), said(1, "Also #7 and #9")] }),
      "GET /api/mentions": () => [
        { id: 7, title: "Fix the login", type: "normal", status: "open", project_id: null, in_trash: false },
      ],
      "GET /api/mentions/pages": () => [],
    });
    renderApp(<TaskHistory task={{ id: 1 }} />);
    const comments = await screen.findByRole("region", { name: "History" });
    await waitFor(() => expect(within(comments).getAllByRole("link", { name: /Fix the login/ })).toHaveLength(2));
    expect(
      within(comments)
        .getAllByRole("link", { name: /Fix the login/ })[0]
        ?.getAttribute("href"),
    ).toBe("/tasks/7");
    // A number that names no task stays text.
    expect(within(comments).getByText("#9")).toBeTruthy();
    const asked = calls.filter((c) => c.path === "/api/mentions").map((c) => c.search.getAll("id"));
    expect(asked).toEqual([["7", "9"]]);
  });

  it("shows an agent a comment names as @7 by its name", async () => {
    const body = "@7 please check, cc @1 and @99; not me@7 nor `@7`";
    fakeApi({
      "GET /api/tasks/1/history": () => ({
        total: 1,
        body: [{ ...at, id: 1, actor: null, type: "commented", changes: { body } }],
      }),
      "GET /api/actors": () => [
        { id: 1, name: "You", kind: "person" },
        { id: 7, name: "dev-bot", kind: "agent" },
      ],
    });
    renderApp(<TaskHistory task={{ id: 1 }} />);
    const comments = await screen.findByRole("region", { name: "History" });
    const named = await within(comments).findByText("@dev-bot");
    expect(named.getAttribute("title")).toBe("@7");
    // Only agents are named: the person's id, an unknown id, a word with @ inside and code stay as written.
    expect(named.parentElement?.textContent).toBe("@dev-bot please check, cc @1 and @99; not me@7 nor @7");
    expect(within(comments).getByText("@7").tagName).toBe("CODE");
  });

  it("sends a comment, clears the box and shows it", async () => {
    let events: object[] = [];
    const calls = fakeApi({
      "GET /api/tasks/1/history": () => ({ total: events.length, body: events }),
      "POST /api/tasks/1/comments": ({ body }) => {
        const added = { ...at, id: 1, via: null, actor: null, type: "commented", changes: body };
        events = [added];
        return { status: 201, body: added };
      },
    });
    renderApp(<TaskHistory task={{ id: 1 }} />);
    const box = screen.getByLabelText("Comment");
    const send = screen.getByRole("button", { name: "Comment" });
    expect((send as HTMLButtonElement).disabled).toBe(true);
    fireEvent.change(box, { target: { value: "Looks good" } });
    box.style.height = "300px"; // dragged by hand
    // Sent from its preview, the box opens on Write again, ready for the next one.
    fireEvent.click(screen.getByRole("tab", { name: "Preview" }));
    fireEvent.click(send);
    expect(await screen.findByText("Looks good")).toBeTruthy();
    expect((box as HTMLTextAreaElement).value).toBe("");
    expect(box.style.height).toBe("");
    await waitFor(() => expect(screen.getByRole("tab", { name: "Write" }).getAttribute("aria-selected")).toBe("true"));
    expect(calls.filter((c) => c.method === "POST").map((c) => c.body)).toEqual([{ body: "Looks good" }]);
  });

  it("keeps what is typed while a comment is sent", async () => {
    let answer = () => {};
    const sent = new Promise<void>((done) => (answer = done));
    fakeApi({ "GET /api/tasks/1/history": () => ({ total: 0, body: [] }) });
    const now = globalThis.fetch;
    vi.stubGlobal("fetch", async (url: string, init?: RequestInit) => {
      if (init?.method !== "POST") return now(url, init);
      await sent;
      return new Response(JSON.stringify({ ...at, id: 1 }), { status: 201 });
    });
    renderApp(<TaskHistory task={{ id: 1 }} />);
    const box = screen.getByLabelText<HTMLTextAreaElement>("Comment");
    fireEvent.change(box, { target: { value: "First" } });
    fireEvent.click(screen.getByRole("button", { name: "Comment" }));
    await screen.findByRole("button", { name: "Commenting…" });
    fireEvent.change(box, { target: { value: "First, and more" } });
    answer();
    await screen.findByRole("button", { name: "Comment" });
    expect(box.value).toBe("First, and more");
  });

  it("says why a comment was not sent", async () => {
    fakeApi({
      "GET /api/tasks/1/history": () => ({ total: 0, body: [] }),
      "POST /api/tasks/1/comments": () => ({ status: 404, body: { detail: "Task 1 not found" } }),
    });
    renderApp(<TaskHistory task={{ id: 1 }} />);
    expect(screen.getByText(/^0\/50,000/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Comment"), { target: { value: "x".repeat(50_001) } });
    expect(screen.getByText(/At most 50,000 characters: remove 1/)).toBeTruthy();
    expect(screen.getByText(/50,001\/50,000/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Comment"), { target: { value: "late" } });
    fireEvent.click(screen.getByRole("button", { name: "Comment" }));
    expect(await screen.findByText(/Could not comment/)).toBeTruthy();
  });

  it("reads the conversation first, and every change once it is asked for or linked to", async () => {
    const calls = fakeApi({ "GET /api/tasks/1/history": () => ({ total: 0, body: [] }) });
    const parts = () => calls.filter((c) => c.path === "/api/tasks/1/history").map((c) => c.search.get("part"));
    const { unmount } = renderApp(<TaskHistory task={{ id: 1 }} />);
    expect(parts()).toEqual(["story"]);
    const all = screen.getByRole("button", { name: "All changes" });
    expect(all.getAttribute("aria-pressed")).toBe("false");
    fireEvent.click(all);
    await waitFor(() => expect(parts()).toEqual(["story", null]));
    expect(all.getAttribute("aria-pressed")).toBe("true");
    unmount();
    renderApp(<TaskHistory task={{ id: 1 }} />, { route: "/tasks/1#activity" });
    expect(screen.getByRole("button", { name: "All changes" }).getAttribute("aria-pressed")).toBe("true");
  });

  it("folds the notes in a row that an agent wrote for itself", async () => {
    const pm = { id: 9, name: "pm-bot", kind: "agent" };
    const said = (id: number, body: string, note: boolean) => ({
      ...at,
      id,
      actor: pm,
      type: "commented",
      changes: note ? { body, note } : { body },
    });
    fakeApi({
      "GET /api/tasks/1/history": () => ({
        total: 3,
        body: [said(3, "Next: merge", true), said(2, "Gave it to dev", true), said(1, "It is ready", false)],
      }),
    });
    renderApp(<TaskHistory task={{ id: 1 }} />);
    const notes = (await screen.findByText("2 notes of pm-bot for its next session")).closest("details");
    expect(notes?.open).toBe(false);
    expect(within(notes ?? document.body).getByText("Gave it to dev")).toBeTruthy();
    expect(screen.getByText("It is ready").closest("details")).toBeNull();
  });
});
