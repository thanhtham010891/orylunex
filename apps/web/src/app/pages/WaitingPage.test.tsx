import { fireEvent, screen, waitFor, within } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { ALICE, makeChange, makeDetail, makeProposal } from "../../features/proposals/testing";
import { fakeApi, renderApp, type Routes } from "../../shared/test/render";
import { WaitingPage } from "./WaitingPage";

/** Waiting for you of project 3, with these proposals and no question. */
function open(waiting: () => ReturnType<typeof makeProposal>[], routes: Routes = {}) {
  const calls = fakeApi({
    "GET /api/projects": () => [],
    "GET /api/questions": () => ({ body: [], total: 0 }),
    "GET /api/proposals": waiting,
    "GET /api/proposals/1": () => makeDetail(makeProposal()),
    ...routes,
  });
  renderApp(<WaitingPage />, { route: "/waiting?project=3" });
  return calls;
}
const button = (name: string) => screen.findByRole<HTMLButtonElement>("button", { name });

describe("the proposals on Waiting for you", () => {
  it("show what a plan would make and what it comes to, and make it once approved", async () => {
    let waiting = [makeProposal()];
    const calls = open(() => waiting, {
      "GET /api/proposals/1": () =>
        makeDetail(makeProposal(), {
          changes: [
            makeChange({ act: "make", new: 1, title: "Search works", milestone: true }),
            makeChange({
              act: "make",
              new: 2,
              title: "Index the pages",
              fields: [
                { name: "title", before: null, after: "Index the pages" },
                { name: "priority", before: null, after: "high" },
                { name: "assignee", before: null, after: "web-1" },
              ],
            }),
            makeChange({ act: "link", new: 1, title: "Search works", blocked_by_new: 2 }),
          ],
          plan: {
            working_days: 4,
            critical_path: [{ new: 2 }, { new: 1 }],
            last_due_date: null,
            without_due_date: [{ new: 2 }],
            conflicts: 1,
          },
        }),
      "POST /api/proposals/1/approve": () => {
        waiting = [];
        return makeProposal({ state: "applied", decided_by: ALICE });
      },
    });
    const card = await screen.findByRole("listitem", { name: "lead-bot proposes a plan" });
    expect(within(card).getByText("search").tagName).toBe("STRONG");
    const changes = await within(card).findByRole("list", { name: "What would change" });
    const rows = within(changes).getAllByRole("listitem");
    expect(rows).toHaveLength(2);
    expect(rows[0]?.textContent).toBe("NewMilestoneSearch worksWaits for Index the pages");
    expect(rows[1]?.textContent).toBe("NewIndex the pagesPriority: High · Assignee: web-1");
    expect(within(card).getByText("4 working days on the longest path · 1 task without a due date")).toBeTruthy();
    expect(within(card).getByText(/Longest path:/).textContent).toBe("Longest path: Index the pages → Search works");
    expect(within(card).getByText(/^1 date earlier/)).toBeTruthy();
    expect(screen.queryByText("Nothing waits for you")).toBeNull();
    expect(calls.find((c) => c.path === "/api/proposals")?.search.toString()).toBe("project=3&person=true");

    fireEvent.click(await button("Approve"));
    expect(await screen.findByText("Approved: the changes are made")).toBeTruthy();
    expect(await screen.findByText("Nothing waits for you")).toBeTruthy();
  });

  it("say what a changed task had and gets, and that its description is not the agreed one", async () => {
    const of = makeProposal({ tool: "update_tasks", tasks: [{ id: 7, title: "Beta" }] });
    open(() => [of], {
      "GET /api/proposals/1": () =>
        makeDetail(of, {
          changes: [
            makeChange({
              task: 7,
              title: "Beta",
              fields: [
                { name: "due", before: "2026-12-20", after: null },
                { name: "description", before: "Old text", after: "New text" },
              ],
            }),
            makeChange({ act: "unlink", task: 7, title: "Beta", blocked_by: 8 }),
            makeChange({ act: "trash", task: 8, title: "Alpha" }),
            makeChange({ act: "attach", task: 8, title: "Alpha" }),
            makeChange({ act: "team" }),
          ],
          texts: [{ task: 7, agreed: "It was this", now: "It is that" }],
          problem: "Task 8 is finished",
        }),
    });
    const list = await screen.findByRole("list", { name: "What would change" });
    const [first, second, third] = within(list).getAllByRole("listitem");
    expect(first?.textContent).toMatch(/^#7 BetaDue date: .*2026.* → None/);
    expect(first?.textContent).toContain("No longer waits for #8 Alpha");
    expect(first?.textContent).toMatch(/Description beforeOld text.*Description afterNew text/);
    expect(second?.textContent).toBe("#8 AlphaMoves to the trashGets a file");
    expect(third?.textContent).toBe("The team of the project");
    expect(screen.getByText("It can no longer be done as proposed: Task 8 is finished")).toBeTruthy();
    expect(screen.getByText("The description of #7 changed since it was last agreed.")).toBeTruthy();
    expect(screen.getByText("It was this")).toBeTruthy();
  });

  it("go back with a reason, which is asked for, and show why an earlier one did", async () => {
    let waiting = [makeProposal()];
    const earlier = makeProposal({ id: 5, state: "sent_back", decided_by: ALICE, reason: "Too large" });
    const calls = open(() => waiting, {
      "GET /api/proposals/1": () => makeDetail(makeProposal(), { earlier: [earlier] }),
      "POST /api/proposals/1/send-back": () => {
        waiting = [];
        return makeProposal({ state: "sent_back" });
      },
    });
    expect(await screen.findByText("Too large")).toBeTruthy();
    expect(screen.getByText(/An earlier one was sent back by alice/)).toBeTruthy();
    fireEvent.click(await button("Send back"));
    const box = screen.getByLabelText("Why proposal 1 is sent back");
    expect(document.activeElement).toBe(box);
    expect((await button("Send back")).disabled).toBe(true);
    fireEvent.change(box, { target: { value: "x".repeat(2_001) } });
    expect(screen.getByText(/remove 1\./)).toBeTruthy();
    fireEvent.change(box, { target: { value: "One milestone first" } });
    fireEvent.keyDown(box, { key: "Enter", metaKey: true });
    expect(await screen.findByText("Sent back to lead-bot")).toBeTruthy();
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ reason: "One milestone first" });
  });

  it("say that nothing changed when it could no longer be done, or why the answer was refused", async () => {
    let answer: unknown = makeProposal({ state: "void", reason: "Task 7 is finished" });
    open(() => [makeProposal()], {
      "POST /api/proposals/1/approve": () => answer,
      "POST /api/proposals/1/send-back": () => ({ status: 409, body: { code: "already_decided", detail: "x" } }),
    });
    await waitFor(async () => expect((await button("Approve")).disabled).toBe(false));
    fireEvent.click(await button("Approve"));
    expect(await screen.findByText("Nothing was changed. Task 7 is finished")).toBeTruthy();
    answer = { status: 409, body: { code: "agents_paused", detail: "x" } };
    await waitFor(async () => expect((await button("Approve")).disabled).toBe(false));
    fireEvent.click(await button("Approve"));
    expect(await screen.findByText(/agents of this project are paused/)).toBeTruthy();
    fireEvent.click(await button("Send back"));
    fireEvent.change(screen.getByLabelText(/^Why proposal/), { target: { value: "No" } });
    fireEvent.click(await button("Send back"));
    expect(await screen.findByText(/Could not send back\. This was decided in the meantime/)).toBeTruthy();
    fireEvent.click(await button("Cancel"));
    expect(screen.queryByLabelText(/^Why proposal/)).toBeNull();
  });

  it("are tried by the server only for the first few; the others wait to be opened, and cannot be approved unseen", async () => {
    const all = [1, 2, 3, 4].map((id) => makeProposal({ id }));
    const calls = open(
      () => all,
      Object.fromEntries(all.map((p) => [`GET /api/proposals/${p.id}`, () => makeDetail(p)])),
    );
    const show = await button("Show what changes");
    const last = () => screen.getAllByRole<HTMLButtonElement>("button", { name: "Approve" })[3];
    expect(last()?.disabled).toBe(true);
    expect(calls.some((c) => c.path === "/api/proposals/4")).toBe(false);
    fireEvent.click(show);
    await waitFor(() => expect(last()?.disabled).toBe(false));
  });

  it("are not asked for in Home, which has no agents; one that cannot be read says so", async () => {
    const calls = fakeApi({ "GET /api/projects": () => [], "GET /api/questions": () => ({ body: [], total: 0 }) });
    const { unmount } = renderApp(<WaitingPage />, { route: "/waiting" });
    expect(await screen.findByText("Nothing waits for you")).toBeTruthy();
    expect(calls.some((c) => c.path === "/api/proposals")).toBe(false);
    unmount();
    open(() => [makeProposal()], { "GET /api/proposals/1": () => ({ status: 500, body: {} }) });
    expect(await screen.findByText("Something went wrong")).toBeTruthy();
    expect((await button("Approve")).disabled).toBe(true);
  });
});
