import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Link } from "react-router";
import { describe, expect, it, vi } from "vitest";
import { fakeApi, renderApp } from "../../shared/test/render";
import { makeTask } from "../tasks/testing";
import { ActivityList } from "./ActivityList";
import { Comments } from "./Comments";

const at = { task_id: 1, created_at: "2026-12-10T00:00:00+00:00", via: "assistant" };

describe("Comments", () => {
  it("previews a comment in markdown, and offers the tasks a # names", async () => {
    fakeApi({
      "GET /api/tasks/1/history": () => ({ total: 0, body: [] }),
      "GET /api/tasks": ({ search }) => ({
        body: search.get("q") === "rep" ? [makeTask({ id: 12, title: "Write the report" })] : [],
        total: 1,
      }),
    });
    renderApp(<Comments task={{ id: 1 }} />);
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
    renderApp(<Comments task={{ id: 1 }} agents={[2, 12, 3]} />);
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
        <Comments task={{ id: 1 }} />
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

  it("shows a task a comment names as that task, all of them read at once", async () => {
    const said = (id: number, body: string) => ({ ...at, id, actor: null, type: "commented", changes: { body } });
    const calls = fakeApi({
      "GET /api/tasks/1/history": () => ({ total: 2, body: [said(2, "Blocked by #7"), said(1, "Also #7 and #9")] }),
      "GET /api/mentions": () => [
        { id: 7, title: "Fix the login", type: "normal", status: "open", project_id: null, in_trash: false },
      ],
    });
    renderApp(<Comments task={{ id: 1 }} />);
    const comments = await screen.findByRole("region", { name: "Comments" });
    await waitFor(() => expect(within(comments).getAllByRole("link", { name: /Fix the login/ })).toHaveLength(2));
    expect(
      within(comments)
        .getAllByRole("link", { name: /Fix the login/ })[0]
        ?.getAttribute("href"),
    ).toBe("/tasks/7");
    // A number that names no task stays text.
    expect(within(comments).getByText("#9")).toBeTruthy();
    // Among comments, "Commented" above each one says nothing.
    expect(within(comments).queryByText("Commented")).toBeNull();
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
    renderApp(<Comments task={{ id: 1 }} />);
    const comments = await screen.findByRole("region", { name: "Comments" });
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
    renderApp(<Comments task={{ id: 1 }} />);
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
    renderApp(<Comments task={{ id: 1 }} />);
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
    renderApp(<Comments task={{ id: 1 }} />);
    expect(screen.getByText(/ 0\/50,000/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Comment"), { target: { value: "x".repeat(50_001) } });
    expect(screen.getByText(/At most 50,000 characters: remove 1/)).toBeTruthy();
    expect(screen.getByText(/50,001\/50,000/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Comment"), { target: { value: "late" } });
    fireEvent.click(screen.getByRole("button", { name: "Comment" }));
    expect(await screen.findByText(/Could not comment/)).toBeTruthy();
  });

  it("reads the conversation of the task, and the Activity its changes, apart", async () => {
    const calls = fakeApi({ "GET /api/tasks/1/history": () => ({ total: 0, body: [] }) });
    renderApp(
      <>
        <Comments task={{ id: 1 }} />
        <ActivityList task={{ id: 1 }} />
      </>,
    );
    expect(await screen.findByText("No comments yet.")).toBeTruthy();
    expect(await screen.findByText("No activity yet.")).toBeTruthy();
    const history = calls.filter((c) => c.path === "/api/tasks/1/history");
    expect(history.map((c) => c.search.get("part")).sort()).toEqual(["changes", "conversation"]);
  });
});
