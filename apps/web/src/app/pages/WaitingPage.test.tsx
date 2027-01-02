import { onlineManager, type QueryClient } from "@tanstack/react-query";
import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { afterEach, describe, expect, it } from "vitest";
import { makeOrbitCode, makeOrbit } from "../../features/orbit/testing";
import { ALICE, makeChange, makeDetail, makeProposal } from "../../features/proposals/testing";
import { makeTask } from "../../features/tasks/testing";
import { keys } from "../../shared/api/keys";
import { fakeApi, renderApp, type Routes } from "../../shared/test/render";
import { WaitingPage } from "./WaitingPage";

/** Waiting for you of project 3, with these proposals and no question. */
function open(waiting: () => ReturnType<typeof makeProposal>[], routes: Routes = {}) {
  const calls = fakeApi({
    "GET /api/projects": () => [],
    "GET /api/questions": () => ({ body: [], total: 0 }),
    "GET /api/proposals": waiting,
    "GET /api/team/stuck": () => [],
    "GET /api/orbit/questions": () => [],
    "GET /api/proposals/1": () => makeDetail(makeProposal()),
    ...routes,
  });
  renderApp(<WaitingPage />, { route: "/waiting?project=3" });
  return calls;
}
const button = (name: string) => screen.findByRole<HTMLButtonElement>("button", { name });
const rows = () =>
  [...screen.getByRole("list", { name: "What waits" }).children].map((card) => card.querySelector("button") as Element);
/** Opens what stands there in the list, and closes the others. */
const pick = (place: number) =>
  rows().forEach((row, i) => {
    if ((row.getAttribute("aria-expanded") === "true") !== (i === place - 1)) fireEvent.click(row);
  });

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
            conflicts: [{ of: { new: 1 }, starts: "2026-12-22", waits_for: { new: 2 }, blocker_due: "2026-12-23" }],
            conflicts_left_out: 2,
          },
        }),
      "POST /api/proposals/1/approve": () => {
        waiting = [];
        return makeProposal({ state: "applied", decided_by: ALICE });
      },
    });
    const card = await screen.findByRole("article", { name: "lead-bot proposes a plan" });
    expect(within(card).getByRole("heading", { name: "The site needs search" })).toBeTruthy();
    const changes = await within(card).findByRole("list", { name: "What would change" });
    const made = within(changes).getAllByRole("listitem");
    expect(made).toHaveLength(2);
    expect(made[0]?.textContent).toBe("NewMilestoneSearch worksWaits for Index the pages");
    expect(made[1]?.textContent).toBe("NewIndex the pagesPriority: High · Assignee: web-1");
    expect(within(card).getByText("4 working days on the longest path · 1 task without a due date")).toBeTruthy();
    expect(within(card).getByText(/Longest path:/).textContent).toBe("Longest path: Index the pages → Search works");
    const misfits = within(card).getByRole("list", { name: "Dates that do not fit" });
    expect(within(misfits).getAllByRole("listitem")).toHaveLength(2);
    expect(misfits.textContent).toMatch(
      /^Search works starts .*22.*, but waits for Index the pages, due .*23.*and 2 more$/,
    );
    expect(screen.queryByText(/^Nothing waits/)).toBeNull();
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

  it("are approved with a note for the agent, which is no rule for later", async () => {
    let waiting = [makeProposal()];
    let paused = true;
    const calls = open(() => waiting, {
      "POST /api/proposals/1/approve": () => {
        if (paused) return { status: 409, body: { code: "agents_paused", detail: "x" } };
        waiting = [];
        return makeProposal({ state: "applied", decided_by: ALICE, reason: "Ship the search first" });
      },
    });
    await waitFor(async () => expect((await button("Approve with a note")).disabled).toBe(false));
    fireEvent.click(await button("Approve with a note"));
    fireEvent.click(await button("Cancel"));
    expect(document.activeElement).toBe(await button("Approve with a note"));
    fireEvent.click(await button("Approve with a note"));
    const box = screen.getByLabelText("Note for approving proposal 1");
    expect(document.activeElement).toBe(box);
    expect(screen.getByText(/belongs in the project's description/).id).toBe(box.getAttribute("aria-describedby"));
    expect((await button("Approve")).disabled).toBe(true);
    fireEvent.change(box, { target: { value: "Ship the search first" } });
    fireEvent.click(await button("Approve"));
    expect(await screen.findByText(/^Could not approve\. .*paused/)).toBeTruthy();
    paused = false;
    fireEvent.keyDown(box, { key: "Enter", metaKey: true });
    expect(await screen.findByText("Approved: the changes are made")).toBeTruthy();
    expect(calls.filter((c) => c.method === "POST").at(-1)?.body).toEqual({ note: "Ship the search first" });
  });

  it("say that nothing changed when it could no longer be done, or why the answer was refused", async () => {
    const all = [makeProposal(), makeProposal({ id: 2 })];
    open(() => all, {
      "GET /api/proposals/2": () => makeDetail(makeProposal({ id: 2 })),
      "POST /api/proposals/2/approve": () => makeProposal({ id: 2, state: "void", reason: "Task 7 is finished" }),
      "POST /api/proposals/1/approve": () => ({ status: 409, body: { code: "agents_paused", detail: "x" } }),
      "POST /api/proposals/1/send-back": () => ({ status: 409, body: { code: "already_decided", detail: "x" } }),
    });
    await button("Approve");
    pick(2);
    await waitFor(async () => expect((await button("Approve")).disabled).toBe(false));
    fireEvent.click(await button("Approve"));
    expect(await screen.findByText("Nothing was changed. Task 7 is finished")).toBeTruthy();
    pick(1);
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

  it("say first what nobody tried, and nothing once all was", async () => {
    const of = makeProposal({
      tool: "update_tasks",
      not_tried: "Nobody opened it on `a phone`",
      milestones: [7],
      tasks: [{ id: 7, title: "M1" }],
    });
    const all = [
      of,
      makeProposal({ id: 2, tool: "update_tasks", milestones: [8, 9], tasks: [{ id: 8, title: "M2" }] }),
    ];
    open(() => all, Object.fromEntries(all.map((p) => [`GET /api/proposals/${p.id}`, () => makeDetail(p)])));
    const said = await screen.findByText("Not tried yet");
    expect(said.nextElementSibling?.querySelector("code")?.textContent).toBe("a phone");
    expect(said.compareDocumentPosition(await button("Approve"))).toBe(Node.DOCUMENT_POSITION_FOLLOWING);
    pick(2);
    expect(screen.getByRole("article", { name: "lead-bot asks you to approve 2 milestones: #8 M2, #9" })).toBeTruthy();
    expect(screen.getAllByText("Not tried yet")).toEqual([said]);
  });

  it("show the tasks that led to a milestone, and fold what its approval changes", async () => {
    const title = "M1";
    const of = makeProposal({
      tool: "update_tasks",
      why: "M1 is ready\n\nAll of it",
      milestones: [7],
      tasks: [{ id: 7, title }],
    });
    const fields = [{ name: "status", before: "To do", after: "done" }];
    open(() => [of], {
      "GET /api/proposals/1": () =>
        makeDetail(of, { changes: [makeChange({ task: 7, title, milestone: true, fields })] }),
      "GET /api/tasks/7/dependencies": () => ({
        body: {
          blocked_by: [makeTask({ id: 8, title: "Search", status: "done" }), makeTask({ id: 9, title: "Filter" })],
          blocking: [],
        },
      }),
    });
    expect(await screen.findByRole("heading", { name: "M1 is ready" })).toBeTruthy();
    expect(screen.getByRole("article", { name: "lead-bot asks you to approve a milestone: #7 M1" })).toBeTruthy();
    const led = await screen.findByRole("list", { name: "Its tasks" });
    expect(
      within(led)
        .getAllByRole("listitem")
        .map((li) => li.textContent),
    ).toEqual(["✓Search", "○Filter (not done)"]);
    const all = (await screen.findByText("See everything that changes")).closest("details");
    expect(all?.open).toBe(false);
    expect(within(all ?? document.body).getByText("To do")).toBeTruthy();
  });

  it("approve no milestone before its tasks are on screen", async () => {
    const of = makeProposal({ tool: "update_tasks", milestones: [7], tasks: [{ id: 7, title: "M1" }] });
    let read = () => {};
    const led = new Promise<void>((resolve) => (read = resolve));
    open(() => [of], {
      "GET /api/proposals/1": () => makeDetail(of),
      "GET /api/tasks/7/dependencies": async () => {
        await led;
        return { blocked_by: [makeTask({ id: 9, title: "Filter" })], blocking: [] };
      },
    });
    expect(await screen.findByText("Loading its tasks")).toBeTruthy();
    await waitFor(() => expect(screen.queryByText("Loading what would change")).toBeNull());
    expect((await button("Approve")).disabled).toBe(true);
    read();
    expect(await screen.findByText("Filter")).toBeTruthy();
    expect((await button("Approve")).disabled).toBe(false);
  });

  it("show another description of the project beside the one it has", async () => {
    const of = makeProposal({ tool: "set_brief" });
    const fields = [{ name: "description", before: "A list", after: "A list with **colours**" }];
    open(() => [of], {
      "GET /api/proposals/1": () => makeDetail(of, { changes: [makeChange({ act: "brief", fields })] }),
    });
    const card = await screen.findByRole("article", {
      name: "lead-bot proposes another description of the project",
    });
    expect((await within(card).findByText("Description of the project now")).parentElement?.textContent).toContain(
      "A list",
    );
    expect(within(card).getByText("colours").tagName).toBe("STRONG");
    expect(within(card).queryByRole("link")).toBeNull();
  });

  it("show first the lines that change in a long description, and both texts on demand", async () => {
    const of = makeProposal({ tool: "set_brief" });
    const same = Array.from({ length: 30 }, (_, i) => `Rule ${i}`).join("\n");
    const fields = [{ name: "description", before: `${same}\nNo libraries`, after: `${same}\nmarked<!-- x -->\u200B` }];
    open(() => [of], {
      "GET /api/proposals/1": () => makeDetail(of, { changes: [makeChange({ act: "brief", fields })] }),
    });
    const box = (await screen.findByText("What changes in the description")).parentElement;
    expect(box?.textContent).toBe(
      "What changes in the description… 29 lines unchangedRule 29−No libraries+marked<!-- x -->⟨U+200B⟩",
    );
    const full = screen.getByText("Both texts in full").closest("details");
    expect(full?.open).toBe(false);
    expect(within(full ?? document.body).getByText("Description proposed")).toBeTruthy();
  });

  it("hide no change of white space, and draw a very long change only on demand", async () => {
    const of = makeProposal({ tool: "set_brief" });
    const long = Array.from({ length: 400 }, (_, i) => `Rule ${i}`).join("\n");
    const before = "Top\r\nsent nowhere\r\nin two  \r\nEnd";
    const fields = [{ name: "description", before, after: `Top\nsent now\rhere\nin two\nEnd\n${long}` }];
    open(() => [of], {
      "GET /api/proposals/1": () => makeDetail(of, { changes: [makeChange({ act: "brief", fields })] }),
    });
    expect(await screen.findByText("The line endings change too (CRLF or LF).")).toBeTruthy();
    expect(screen.getByText("sent now⟨U+000D⟩here")).toBeTruthy();
    expect(screen.getByText("in two⟨U+0020⟩⟨U+0020⟩")).toBeTruthy();
    expect(screen.queryByText("Rule 399", { selector: "ins span" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "106 more lines not shown: show them" }));
    expect(screen.getByText("Rule 399", { selector: "ins span" })).toBeTruthy();
  });

  it("say so when only the line endings change, mixed ones too", async () => {
    const of = makeProposal({ tool: "set_brief" });
    const fields = [{ name: "description", before: "Top\na\r\nb\nc", after: "Top\na\nb\r\nc" }];
    open(() => [of], {
      "GET /api/proposals/1": () => makeDetail(of, { changes: [makeChange({ act: "brief", fields })] }),
    });
    expect(await screen.findByText("The line endings change too (CRLF or LF).")).toBeTruthy();
  });

  it("are tried by the server only once they are open, and cannot be approved unseen", async () => {
    const all = [1, 2].map((id) => makeProposal({ id }));
    const calls = open(
      () => all,
      Object.fromEntries(all.map((p) => [`GET /api/proposals/${p.id}`, () => makeDetail(p)])),
    );
    await waitFor(async () => expect((await button("Approve")).disabled).toBe(false));
    expect(calls.some((c) => c.path === "/api/proposals/2")).toBe(false);
    pick(2);
    expect((await button("Approve")).disabled).toBe(true);
    await waitFor(async () => expect((await button("Approve")).disabled).toBe(false));
  });

  it("are not asked for in Home, which has no agents; one that cannot be read says so", async () => {
    const calls = fakeApi({ "GET /api/projects": () => [], "GET /api/questions": () => ({ body: [], total: 0 }) });
    const { unmount } = renderApp(<WaitingPage />, { route: "/waiting" });
    expect(await screen.findByText("Nothing waits here")).toBeTruthy();
    expect(calls.some((c) => c.path === "/api/proposals")).toBe(false);
    unmount();
    open(() => [makeProposal()], { "GET /api/proposals/1": () => ({ status: 500, body: {} }) });
    expect(await screen.findByText("Something went wrong")).toBeTruthy();
    expect((await button("Approve")).disabled).toBe(true);
  });
});

describe("the proposals on Waiting for you, while others decide and propose", () => {
  afterEach(() => onlineManager.setOnline(true));

  const DECIDED = { decided_by: ALICE, decided_at: "2026-12-20T10:00:00+00:00" };
  const trash = (id: number) =>
    makeProposal({ id, tool: "trash_tasks", tasks: [{ id: id + 10, title: `M${id}` }], why: `Why ${id}` });
  const changes = (id: number) => [makeChange({ act: "trash", task: id + 10, title: `M${id}` })];
  const name = (id: number) => `lead-bot proposes to move tasks to the trash: #${id + 10} M${id}`;
  const card = (id: number) => screen.getByRole("article", { name: name(id) });
  const order = () => rows().map((row) => /Why (\d)/.exec(row.textContent)?.[1]);
  const approve = (id: number) => within(card(id)).getByRole<HTMLButtonElement>("button", { name: "Approve" });
  const refresh = (client: QueryClient) => act(() => client.invalidateQueries({ queryKey: keys.proposals }));

  /** Waiting for you with these ones; `now` holds what the server would say of each, which a test changes. */
  function serve(ids: number[], { project = {}, routes = {} }: { project?: object; routes?: Routes } = {}) {
    const now = new Map(ids.map((id) => [id, makeDetail(trash(id), { changes: changes(id) })]));
    const calls = fakeApi({
      "GET /api/projects": () => [
        {
          id: 3,
          name: "Website",
          agents_paused_at: null,
          statuses: [{ name: "Shipped", category: "done" }],
          ...project,
        },
      ],
      "GET /api/questions": () => ({ body: [], total: 0 }),
      "GET /api/proposals": () => [...now.values()].filter((p) => p.state === "waits_person"),
      ...Object.fromEntries([1, 2, 3, 4].map((id) => [`GET /api/proposals/${id}`, () => now.get(id)])),
      ...Object.fromEntries(
        ids.map((id) => [
          `POST /api/proposals/${id}/approve`,
          () => {
            const done = makeDetail(trash(id), { ...DECIDED, state: "applied" });
            now.set(id, done);
            return done;
          },
        ]),
      ),
      ...routes,
    });
    const { client } = renderApp(<WaitingPage />, { route: "/waiting?project=3" });
    return { now, calls, client };
  }
  const ready = (id: number) => waitFor(() => expect(approve(id).disabled).toBe(false));

  it("keep a decided one in its place, as it was, so that no other comes under the pointer", async () => {
    const { calls } = serve([1, 2]);
    await screen.findByRole("article", { name: name(1) });
    await ready(1);
    fireEvent.click(approve(1));
    expect(await within(card(1)).findByText("Approved by alice")).toBeTruthy();
    await waitFor(() => expect(calls.filter((c) => c.path === "/api/proposals").length).toBeGreaterThan(1));
    expect(order()).toEqual(["1", "2"]);
    expect(within(card(1)).getByText("Moves to the trash")).toBeTruthy();
    expect(within(card(1)).queryByRole("button")).toBeNull();
    expect(document.activeElement?.textContent).toBe("Approved by alice");
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(1);
  });

  it("keep a replaced one in its place, and add the new one last", async () => {
    const { now, client } = serve([1, 2]);
    await screen.findByRole("article", { name: name(1) });
    await ready(1);
    now.set(1, makeDetail(trash(1), { state: "replaced", decided_at: DECIDED.decided_at }));
    now.set(3, makeDetail(trash(3), { changes: changes(3) }));
    await refresh(client);
    expect(await within(card(1)).findByText("Replaced by a newer proposal")).toBeTruthy();
    expect(order()).toEqual(["1", "2", "3"]);
    expect(within(card(1)).queryByRole("button")).toBeNull();
  });

  it("say what became of one whose answer was lost, and leave the others where they are", async () => {
    const { now } = serve([1, 2], {
      routes: {
        "POST /api/proposals/1/approve": () => {
          now.set(1, makeDetail(trash(1), { ...DECIDED, state: "applied" }));
          throw new TypeError("Failed to fetch");
        },
      },
    });
    await screen.findByRole("article", { name: name(1) });
    await ready(1);
    fireEvent.click(approve(1));
    expect(await within(card(1)).findByText("Approved by alice")).toBeTruthy();
    expect(order()).toEqual(["1", "2"]);
  });

  it("keep a reason that was being written when somebody else decided", async () => {
    const { now, client } = serve([1]);
    fireEvent.click(await button("Send back"));
    fireEvent.change(screen.getByLabelText(/^Why proposal/), { target: { value: "Keep M1" } });
    now.set(1, makeDetail(trash(1), { ...DECIDED, state: "sent_back", reason: "Not now" }));
    await refresh(client);
    expect(await screen.findByText("Sent back by alice")).toBeTruthy();
    expect(screen.getByText("Not now")).toBeTruthy();
    const box = screen.getByLabelText<HTMLTextAreaElement>(/^Why proposal/);
    expect([box.value, box.readOnly]).toEqual(["Keep M1", true]);
    expect(screen.queryByRole("button", { name: "Send back" })).toBeNull();
  });

  it("show the note somebody else approved one with, and send none that was not written", async () => {
    const { now, client, calls } = serve([1, 2]);
    await screen.findByRole("article", { name: name(1) });
    pick(2);
    await ready(2);
    fireEvent.click(approve(2));
    expect(await within(card(2)).findByText("Approved by alice")).toBeTruthy();
    expect(calls.find((c) => c.method === "POST")?.body).toBeUndefined();
    now.set(1, makeDetail(trash(1), { ...DECIDED, state: "applied", reason: "Keep its files" }));
    await refresh(client);
    pick(1);
    expect(await within(card(1)).findByText("Keep its files")).toBeTruthy();
  });

  it("keep a note that was being written when something stops the proposal", async () => {
    const { now, client } = serve([1]);
    await screen.findByRole("article", { name: name(1) });
    await ready(1);
    fireEvent.click(await button("Approve with a note"));
    const box = screen.getByLabelText<HTMLTextAreaElement>(/^Note for/);
    fireEvent.change(box, { target: { value: "Keep its files" } });
    now.set(1, makeDetail(trash(1), { problem: "Task 11 is finished" }));
    await refresh(client);
    expect(await screen.findByText(/Task 11 is finished/)).toBeTruthy();
    expect([approve(1).disabled, box.value]).toEqual([true, "Keep its files"]);
    fireEvent.click(await button("Cancel"));
    expect(document.activeElement).toBe(await button("Send back"));
  });

  it("say, also to who only hears the page, that a note changed nothing", async () => {
    const fault = "Task 11 is finished\n\nApproved with the note: Keep its files";
    serve([1], {
      routes: { "POST /api/proposals/1/approve": () => ({ ...trash(1), ...DECIDED, state: "void", reason: fault }) },
    });
    await screen.findByRole("article", { name: name(1) });
    await ready(1);
    fireEvent.click(await button("Approve with a note"));
    const box = screen.getByLabelText(/^Note for/);
    fireEvent.change(box, { target: { value: "Keep its files" } });
    fireEvent.keyDown(box, { key: "Enter", metaKey: true });
    const said = await screen.findByText(/^Nothing was changed\. Task 11 is finished\s+Approved with the note: Keep/);
    expect(said.closest("[aria-live]")?.getAttribute("aria-live")).toBe("polite");
  });

  it("cannot be approved while something stops them, and can again once nothing does", async () => {
    const { now, client } = serve([1]);
    const found = now.get(1);
    if (!found) throw new Error("no proposal");
    now.set(1, { ...found, changes: [], problem: "lead-bot is no longer the PM of this project" });
    expect(await screen.findByText(/lead-bot is no longer the PM/)).toBeTruthy();
    expect(approve(1).disabled).toBe(true);
    now.set(1, found);
    await refresh(client);
    expect(await screen.findByText("Moves to the trash")).toBeTruthy();
    expect(approve(1).disabled).toBe(false);
    // A new problem says so, over what was shown.
    now.set(1, { ...found, changes: [], problem: "Task 11 is finished" });
    await refresh(client);
    expect(await screen.findByText(/Task 11 is finished/)).toBeTruthy();
    expect(screen.getByText("Moves to the trash")).toBeTruthy();
    expect(approve(1).disabled).toBe(true);
  });

  it("say that the agents are paused, and can only be sent back then", async () => {
    serve([1], { project: { agents_paused_at: "2026-12-20T09:00:00+00:00" } });
    expect(await screen.findByText(/^The agents are paused/)).toBeTruthy();
    expect(await screen.findByText("Moves to the trash")).toBeTruthy();
    expect(approve(1).disabled).toBe(true);
    expect((await button("Send back")).disabled).toBe(false);
  });

  it("fail at once offline, and are not approved later", async () => {
    const { calls } = serve([1], {
      routes: {
        "POST /api/proposals/1/approve": () => {
          throw new TypeError("Failed to fetch");
        },
      },
    });
    await screen.findByRole("article", { name: name(1) });
    await ready(1);
    onlineManager.setOnline(false);
    fireEvent.click(approve(1));
    expect(await screen.findByText(/^Could not approve. Could not reach the server/)).toBeTruthy();
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(1);
  });

  it("say where the code of a milestone they finish is", async () => {
    const milestones = makeOrbitCode().milestones.map((m) => ({ ...m, task: 40 }));
    let code = makeOrbitCode({ milestones });
    const orbit = () => makeOrbit({ doing: "waiting", code });
    const { now, client } = serve([1], {
      routes: {
        "GET /api/projects/3/orbit": orbit,
        "POST /api/projects/3/orbit/fetch": () => {
          code = makeOrbitCode({ milestones: code.merged.length ? [] : milestones, at: code.at + 1, merged: merges });
          return orbit();
        },
      },
    });
    let merges: number[] = [];
    const status = (after: string) =>
      makeDetail(trash(1), {
        changes: [
          makeChange({
            task: 40,
            title: "Beta",
            milestone: true,
            fields: [{ name: "status", before: "To do", after }],
          }),
        ],
      });
    now.set(1, status("Doing"));
    expect(await screen.findByText("Doing")).toBeTruthy();
    expect(screen.queryByText(/git merge/)).toBeNull();
    now.set(1, status("Shipped"));
    await refresh(client);
    expect(await screen.findByText("git switch main && git merge aaaaaaaaaaaa")).toBeTruthy();
    fireEvent.click(await button("I merged it"));
    expect(await screen.findByText("It is not in main yet.")).toBeTruthy();
    merges = [40];
    fireEvent.click(await button("I merged it"));
    expect(await screen.findByText("Merged into main.")).toBeTruthy();
    expect(screen.queryByText(/git merge/)).toBeNull();
  });

  it("put the milestones first, and say how much there is", async () => {
    const { now } = serve([1]);
    const made = (place: number, milestone: boolean) =>
      makeChange({ act: "make", new: place, title: `T${place}`, milestone });
    now.set(1, makeDetail(trash(1), { changes: [made(1, false), made(2, false), made(3, true)] }));
    expect(await screen.findByText("2 new tasks, 1 new milestone")).toBeTruthy();
    const listed = within(screen.getByRole("list", { name: "What would change" })).getAllByRole("listitem");
    expect(listed.map((r) => r.textContent)).toEqual(["NewMilestoneT3", "NewT1", "NewT2"]);
  });

  it("keep the focus where the button that was used stood", async () => {
    serve([1]);
    await button("Send back");
    const back = () => within(card(1)).getByRole("button", { name: "Send back" });
    fireEvent.click(back());
    fireEvent.click(within(card(1)).getByRole("button", { name: "Cancel" }));
    expect(document.activeElement).toBe(back());
    expect(document.getElementById(back().getAttribute("aria-describedby") ?? "")?.textContent).toBe(name(1));
  });

  it("say that what would change is being loaded", async () => {
    serve([1], { routes: { "GET /api/proposals/1": () => new Promise(() => {}) } });
    expect(await screen.findByText("Loading what would change")).toBeTruthy();
  });
});

describe("the tasks agents are stuck on", () => {
  const stuck = (fields: object = {}) => ({
    task: { id: 7, title: "Build the search" },
    project_id: 3,
    actor: { id: 2, name: "ann.web", kind: "agent" },
    reason: "The setup command of the project fails.",
    since: "2026-12-10T09:00:00+00:00",
    ...fields,
  });

  it("show with why, and lead to the comments of the task", async () => {
    const calls = open(() => [], {
      "GET /api/team/stuck": () => [stuck(), stuck({ task: { id: 8, title: "Test it" }, reason: null })],
    });
    const first = await screen.findByRole("article", { name: "Build the search" });
    expect(first.textContent).toMatch(/ann\.web is stuck on #7, .*The setup command .* fails\./);
    expect(within(first).getByRole("link", { name: "Open the task" }).getAttribute("href")).toBe("/tasks/7#comments");
    pick(2);
    expect(screen.getByRole("article", { name: "Test it" }).textContent).toContain(
      "Write a comment on the task, or change it, and they try again.",
    );
    expect(screen.queryByText(/^Nothing waits/)).toBeNull();
    expect(calls.find((c) => c.path === "/api/team/stuck")?.search.toString()).toBe("project=3");
  });

  it("keep what is written while those that could not be read are asked for again", async () => {
    let asked = 0;
    const no = { status: 500, body: { detail: "No" } };
    fakeApi({
      "GET /api/projects": () => [],
      "GET /api/questions": () => ({ body: [], total: 0 }),
      "GET /api/orbit/questions": () => [],
      "GET /api/proposals": () => [makeProposal()],
      "GET /api/proposals/1": () => makeDetail(makeProposal()),
      "GET /api/team/stuck": () => (asked++ ? new Promise(() => {}) : no),
    });
    renderApp(<WaitingPage />, { route: "/waiting?project=3" });
    fireEvent.click(await button("Send back"));
    const note = screen.getByLabelText<HTMLTextAreaElement>(/^Why proposal/);
    fireEvent.change(note, { target: { value: "Half a" } });
    fireEvent.click(await button("Retry"));
    await waitFor(() => expect(asked).toBe(2));
    expect([note.isConnected, note.value]).toEqual([true, "Half a"]);
  });

  it("say so when they cannot be read, and not that nothing waits", async () => {
    open(() => [], { "GET /api/team/stuck": () => ({ status: 500, body: { detail: "No" } }) });
    expect(await screen.findByText("Something went wrong")).toBeTruthy();
    expect(screen.queryByText(/^Nothing waits/)).toBeNull();
  });
});
