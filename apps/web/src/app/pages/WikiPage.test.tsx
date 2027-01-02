import { act, createEvent, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { Outlet, Route, Routes, useLocation } from "react-router";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { makeProject } from "../../features/projects/testing";
import { makeChange, makeDetail, makeProposal } from "../../features/proposals/testing";
import { makePage, makeTitle, PAGES } from "../../features/wiki/testing";
import { type Call, fakeApi, renderApp, type Routes as Api } from "../../shared/test/render";
import { WikiPage } from "./WikiPage";

type Page = ReturnType<typeof makePage>;
type PageTitle = (typeof PAGES)[number];

const wide = (matches: boolean) =>
  vi.stubGlobal("matchMedia", (media: string) => Object.assign(new EventTarget(), { matches, media }));

function Where() {
  const { pathname, search, hash } = useLocation();
  return <output data-testid="where">{pathname + search + hash}</output>;
}
const where = () => screen.getByTestId("where").textContent;

/** The wiki of project 9 at `route`, over `pages`; `shown`: what the page read says besides its title. */
function open(
  route: string,
  { pages = PAGES, shown = {}, api = {} }: { pages?: PageTitle[]; shown?: Partial<Page>; api?: Api } = {},
) {
  const now = { pages, shown };
  const one = ({ id, title, parent_id }: PageTitle) => makePage({ id, title, parent_id, ...now.shown });
  const calls = fakeApi({
    "GET /api/projects": () => [makeProject({ id: 9, name: "Shop" })],
    "GET /api/actors": () => [],
    "GET /api/proposals": () => [],
    "GET /api/projects/9/wiki": () => now.pages,
    "GET /api/projects/9/team": () => ({ lead: { id: 5, name: "pm-bot", disabled: false }, teammates: [] }),
    ...Object.fromEntries(
      pages.flatMap((p): [string, () => unknown][] => [
        [`GET /api/wiki/${p.id}`, () => one(p)],
        [`GET /api/tasks/${p.id}/history`, () => ({ body: [], total: 0 })],
        [`GET /api/tasks/${p.id}/attachments`, () => []],
        [
          `GET /api/tasks/${p.id}/mentions`,
          () => ({ mentions: [], mentioned_in: [], pages: [], pages_mentioned_in: [] }),
        ],
      ]),
    ),
    ...api,
  });
  const beside = vi.fn();
  renderApp(
    <>
      <Where />
      <Routes>
        <Route element={<Outlet context={beside} />}>
          <Route path="/projects/:projectId/wiki/:pageId?" element={<WikiPage />} />
          <Route path="*" element={null} />
        </Route>
      </Routes>
    </>,
    { route },
  );
  const sent = (method: string, path: string): Call | undefined =>
    calls.find((c) => c.method === method && c.path === path);
  return { now, calls, sent, beside };
}
const tree = () => within(screen.getByRole("region", { name: "Pages of the wiki" }));
const editor = () => screen.getByLabelText<HTMLTextAreaElement>("Text", { selector: "textarea" });
const title = (name: string) => screen.findByRole("heading", { name, level: 1 });
const menuOf = (page: string) => fireEvent.click(tree().getByRole("button", { name: `Actions of ${page}` }));
const pick = (item: string) => fireEvent.click(screen.getByRole("menuitem", { name: item }));

describe("WikiPage", () => {
  beforeEach(() => wide(true));
  afterEach(() => localStorage.clear());

  it("opens the first page beside the tree, and asks for room for it", async () => {
    const { beside } = open("/projects/9/wiki");
    expect(await title("Product")).toBeTruthy();
    expect(where()).toBe("/projects/9/wiki/1");
    expect(tree().getByRole("link", { current: "page" }).textContent).toBe("Product");
    expect(beside).toHaveBeenLastCalledWith("lg:pl-[272px]");
    fireEvent.click(tree().getByRole("button", { name: "Hide the pages" }));
    expect(beside).toHaveBeenLastCalledWith("lg:pl-10");
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Show the pages" }));
    fireEvent.click(screen.getByRole("button", { name: "Show the pages" }));
    expect(beside).toHaveBeenLastCalledWith("lg:pl-[272px]");
    expect(document.activeElement).toBe(screen.getByRole("button", { name: "Hide the pages" }));
    fireEvent.click(screen.getByRole("button", { name: "Hide the pages" }));
    fireEvent.keyDown(document.body, { key: "/" });
    expect(beside).toHaveBeenLastCalledWith("lg:pl-[272px]");
    expect(document.activeElement).toBe(tree().getByLabelText("Search the wiki"));
  });

  it("gives the focus back to the menu from a dialog, and closes a row's menu when the tree scrolls", async () => {
    open("/projects/9/wiki/1");
    await title("Product");
    const more = screen.getByLabelText("More actions");
    fireEvent.click(more);
    fireEvent.click(screen.getByRole("button", { name: "Edit tags" }));
    expect(more.closest("details")?.open).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(document.activeElement).toBe(more);
    menuOf("Words");
    fireEvent.wheel(tree().getByRole("link", { name: "Words" }));
    expect(screen.queryByRole("menu")).toBeNull();
  });

  it("finds a place by words without accents, and says when there is none", async () => {
    open("/projects/9/wiki/new", { pages: [makeTitle(1, "Đặt vé"), makeTitle(2, "Words")] });
    await title("New page");
    fireEvent.click(screen.getByRole("button", { name: /Top of the wiki/ }));
    const find = (words: string) =>
      fireEvent.change(screen.getByLabelText("Find a place"), { target: { value: words } });
    find("dat ve");
    expect(screen.getAllByRole("radio")).toHaveLength(1);
    expect(screen.getByLabelText("Đặt vé")).toBeTruthy();
    find("nothing");
    expect(screen.getByText("No page has “nothing”.")).toBeTruthy();
  });

  it("says that a page is in the trash", async () => {
    open("/projects/9/wiki/12", {
      api: { "GET /api/mentions/pages": () => [{ id: 12, title: "Old", project_id: 9, in_trash: true }] },
    });
    expect(await screen.findByText("Page #12 is in the trash, or was deleted.")).toBeTruthy();
  });

  it("shows the tree alone on a phone, and a way back to it from a page", async () => {
    wide(false);
    open("/projects/9/wiki");
    fireEvent.click(await screen.findByRole("link", { name: "Words" }));
    expect(await title("Words")).toBeTruthy();
    expect(screen.getByRole("link", { name: "All pages" }).getAttribute("href")).toBe("/projects/9/wiki");
  });

  it("says what belongs in a wiki without a page, and makes the first", async () => {
    const { now, sent, beside } = open("/projects/9/wiki", {
      pages: [],
      api: {
        "POST /api/projects/9/wiki": ({ body }) => {
          now.pages = [makeTitle(8, (body as Page).title)];
          return makePage({ id: 8, title: (body as Page).title });
        },
        "GET /api/wiki/8": () => makePage({ id: 8, title: "How we ship" }),
      },
    });
    expect(await screen.findByText("Nothing in the wiki yet")).toBeTruthy();
    expect(beside).toHaveBeenLastCalledWith("");
    fireEvent.click(screen.getByRole("link", { name: "New page" }));
    fireEvent.click(await screen.findByRole("button", { name: "Create page" }));
    expect(screen.getByText("Title is required.")).toBeTruthy();
    fireEvent.change(screen.getByLabelText(/Title/), { target: { value: "How we ship" } });
    fireEvent.change(screen.getByLabelText("Text"), { target: { value: "By hand." } });
    fireEvent.change(screen.getByLabelText("Tags"), { target: { value: "ops, a b" } });
    fireEvent.click(screen.getByRole("button", { name: "Create page" }));
    expect(screen.getByText(/“a b”: a tag has no spaces/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Tags"), { target: { value: "ops" } });
    fireEvent.click(screen.getByRole("button", { name: "Create page" }));
    expect(await title("How we ship")).toBeTruthy();
    expect(sent("POST", "/api/projects/9/wiki")?.body).toEqual({
      title: "How we ship",
      text: "By hand.",
      tags: ["ops"],
      parent_id: null,
    });
    expect(where()).toBe("/projects/9/wiki/8");
  });

  it("makes a page inside another, and offers only places with room", async () => {
    open("/projects/9/wiki/4", { pages: [...PAGES, makeTitle(8, "Restore", 6)] });
    await title("Release");
    menuOf("Backup");
    pick("New page inside");
    expect(where()).toBe("/projects/9/wiki/new?in=6");
    fireEvent.click(await screen.findByRole("button", { name: "Place: Release › Server › Backup" }));
    expect(screen.getByRole<HTMLInputElement>("radio", { name: "Backup" }).checked).toBe(true);
    expect(screen.getByRole<HTMLInputElement>("radio", { name: /^Restore/ }).disabled).toBe(true);
    fireEvent.change(screen.getByLabelText("Find a place"), { target: { value: "pro" } });
    fireEvent.click(screen.getByRole("radio", { name: "Product" }));
    expect(screen.getByRole("button", { name: "Place: Product", expanded: true })).toBeTruthy();
  });

  it("closes a folder and opens it again for a page inside it", async () => {
    open("/projects/9/wiki/1");
    await title("Product");
    fireEvent.click(tree().getByRole("button", { name: "Pages in Release" }));
    expect(tree().queryByRole("link", { name: "Backup" })).toBeNull();
    fireEvent.keyDown(tree().getByRole("link", { name: "Release" }), { key: "ArrowRight" });
    act(() => tree().getByRole("link", { name: "Server" }).focus());
    fireEvent.keyDown(tree().getByRole("link", { name: "Server" }), { key: "ArrowDown" });
    expect(document.activeElement?.textContent).toBe("Backup");
    fireEvent.keyDown(tree().getByRole("link", { name: "Release" }), { key: "ArrowLeft" });
    expect(tree().queryByRole("link", { name: "Backup" })).toBeNull();
  });

  it("moves a page a step with the menu, which stays, or to a place that is chosen, with an Undo", async () => {
    const { calls } = open("/projects/9/wiki/1", { api: { "PUT /api/wiki/7/place": () => makePage({ id: 7 }) } });
    await title("Product");
    menuOf("Words");
    expect(screen.getByRole("menuitem", { name: "Move down" }).getAttribute("aria-disabled")).toBe("true");
    pick("Move up");
    expect(screen.getByRole("menu", { name: "Words" })).toBeTruthy();
    await waitFor(() => expect(screen.getByRole("menuitem", { name: "Move up" }).ariaDisabled).toBeNull());
    pick("Move to…");
    const dialog = within(screen.getByRole("dialog", { name: "Move to…" }));
    fireEvent.click(dialog.getByRole("radio", { name: "Server" }));
    fireEvent.click(dialog.getByRole("button", { name: "Move" }));
    expect(await screen.findByText("Moved to “Server”")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() =>
      expect(calls.filter((c) => c.method === "PUT").map((c) => c.body)).toEqual([
        { parent_id: null, before: 4 },
        { parent_id: 5 },
        { parent_id: null, after: 4 },
      ]),
    );
  });

  it("moves a page by dragging it between two others, or onto one", async () => {
    const { calls } = open("/projects/9/wiki/1", { api: { "PUT /api/wiki/7/place": () => makePage({ id: 7 }) } });
    await title("Product");
    const row = (id: number) => document.querySelector<HTMLElement>(`[data-row="${id}"]`) ?? document.body;
    const drag = (type: "dragStart" | "dragOver" | "drop", id: number, y = 0) => {
      vi.spyOn(row(id), "getBoundingClientRect").mockReturnValue({ top: 0, height: 100 } as DOMRect);
      const event = createEvent[type](row(id), { dataTransfer: { setData: () => undefined, types: [] } });
      Object.defineProperty(event, "clientY", { value: y });
      fireEvent(row(id), event);
      return event.defaultPrevented;
    };
    const put = (id: number, y: number) => {
      drag("dragStart", 7);
      const may = drag("dragOver", id, y);
      drag("drop", id, y);
      return may;
    };
    expect(put(2, 10)).toBe(true);
    expect(put(5, 50)).toBe(true);
    expect(put(7, 50)).toBe(false);
    await waitFor(() =>
      expect(calls.filter((c) => c.method === "PUT").map((c) => c.body)).toEqual([
        { parent_id: 1, before: 2 },
        { parent_id: 5 },
      ]),
    );
  });

  it("says that an Undo was refused, also once the wiki is left", async () => {
    let moves = 0;
    open("/projects/9/wiki/1", {
      api: { "PUT /api/wiki/7/place": () => (moves++ ? { status: 404, body: { detail: "x" } } : makePage({ id: 7 })) },
    });
    await title("Product");
    menuOf("Words");
    pick("Move to…");
    const dialog = within(screen.getByRole("dialog", { name: "Move to…" }));
    // Where the dialog gives it back to.
    expect(document.activeElement).toBe(tree().getByRole("button", { name: "Actions of Words" }));
    fireEvent.click(dialog.getByRole("radio", { name: "Server" }));
    fireEvent.click(dialog.getByRole("button", { name: "Move" }));
    await screen.findByText("Moved to “Server”");
    fireEvent.click(screen.getByRole("link", { name: "Shop" }));
    expect(screen.queryByRole("region", { name: "Pages of the wiki" })).toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    expect(await screen.findByText(/no longer exists/)).toBeTruthy();
  });

  it("finds pages by words and by number, and shows all again", async () => {
    const { sent } = open("/projects/9/wiki/1", {
      api: {
        "GET /api/projects/9/wiki/search": ({ search }) =>
          search.get("q") === "7"
            ? { body: [], total: 0 }
            : { body: [{ ...makeTitle(3, "Prices", 1), excerpt: "A **price** is final" }], total: 1 },
      },
    });
    await title("Product");
    const box = tree().getByLabelText("Search the wiki");
    fireEvent.change(box, { target: { value: "price" } });
    expect((await tree().findByRole("status")).textContent).toBe("1 page");
    expect(tree().getByRole("link").textContent).toBe("PricesA price is final");
    fireEvent.change(box, { target: { value: "#7" } });
    await waitFor(() => expect(tree().getByRole("link").textContent).toBe("Words"));
    fireEvent.keyDown(box, { key: "Escape" });
    expect(tree().getByRole("link", { name: "Backup" })).toBeTruthy();
    expect(sent("GET", "/api/projects/9/wiki/search")?.search.get("q")).toBe("price");
  });

  it("confirms the text of an agent, and takes it back with Undo", async () => {
    const agent = { id: 5, name: "pm-bot", kind: "agent" } as const;
    const alice = { id: 1, name: "alice", kind: "human" } as const;
    const { now, sent } = open("/projects/9/wiki/1", {
      shown: { agreed: false, edited_by: agent, version: 4 },
      api: {
        "PUT /api/wiki/1/confirmation": () => {
          now.shown = { agreed: true, edited_by: agent, confirmed_by: alice, confirmed_at: "2026-12-02T00:00:00Z" };
          return makePage(now.shown);
        },
        "DELETE /api/wiki/1/confirmation": () => makePage(),
      },
    });
    expect(await screen.findByText(/^Written by pm-bot/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Confirm" }));
    expect(await screen.findByText(/^Confirmed by alice/)).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Confirm" })).toBeNull();
    expect(sent("PUT", "/api/wiki/1/confirmation")?.body).toEqual({ version: 4 });
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(sent("DELETE", "/api/wiki/1/confirmation")).toBeTruthy());
  });

  it("edits the title, the text and the tags in place, and ticks a box", async () => {
    const edits: unknown[] = [];
    open("/projects/9/wiki/1", {
      shown: { text: "- [ ] one", version: 3 },
      api: {
        "PATCH /api/wiki/1": ({ body }) => {
          edits.push(body);
          return makePage({ text: "- [ ] one", version: 3 });
        },
      },
    });
    await title("Product");
    const save = () => fireEvent.click(screen.getByRole("button", { name: "Save" }));
    fireEvent.click(await screen.findByRole("checkbox"));
    await waitFor(() => expect(edits).toHaveLength(1));
    fireEvent.click(screen.getByRole("button", { name: "Edit title" }));
    fireEvent.change(screen.getByRole("textbox", { name: "Title" }), { target: { value: "Goods" } });
    save();
    await waitFor(() => expect(edits).toHaveLength(2));
    await title("Product");
    fireEvent.click(screen.getByRole("button", { name: "Edit text" }));
    fireEvent.change(editor(), { target: { value: "New" } });
    save();
    await waitFor(() => expect(edits).toHaveLength(3));
    fireEvent.click(screen.getByRole("button", { name: "Edit tags" }));
    fireEvent.change(screen.getByLabelText("Tags"), { target: { value: "#bad tag" } });
    save();
    expect(screen.getByText(/a tag has no spaces/)).toBeTruthy();
    fireEvent.change(screen.getByLabelText("Tags"), { target: { value: "shop" } });
    save();
    await waitFor(() =>
      expect(edits).toEqual([
        { version: 3, text: "- [x] one" },
        { version: 3, title: "Goods" },
        { version: 3, text: "New" },
        { version: 3, tags: ["shop"] },
      ]),
    );
  });

  it("moves a page and those inside to the trash, goes to the one above, and brings them back with Undo", async () => {
    const { now, sent } = open("/projects/9/wiki/5", {
      api: {
        "DELETE /api/wiki/5": () => {
          now.pages = PAGES.filter((p) => p.id !== 5 && p.id !== 6);
          return makePage({ id: 5 });
        },
        "POST /api/wiki/5/restore": () => makePage({ id: 5 }),
      },
    });
    await title("Server");
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    expect(screen.getByText(/“Server” and the 1 page inside move to the trash/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Move 2 pages to trash" }));
    expect(await title("Release")).toBeTruthy();
    expect(tree().queryByRole("link", { name: "Server" })).toBeNull();
    expect(screen.getByText("2 pages moved to the trash")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Undo" }));
    await waitFor(() => expect(sent("POST", "/api/wiki/5/restore")).toBeTruthy());
  });

  it("stays on a page that could not be deleted, and says why", async () => {
    open("/projects/9/wiki/7", {
      api: { "DELETE /api/wiki/7": () => ({ status: 409, body: { detail: "x", code: "version_conflict" } }) },
    });
    await title("Words");
    fireEvent.click(screen.getByRole("button", { name: "Delete" }));
    fireEvent.click(screen.getByRole("button", { name: "Move to trash" }));
    expect(await screen.findByText(/changed elsewhere/)).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(where()).toBe("/projects/9/wiki/7");
  });

  it("tells what happened to a page, and puts an old text back into the editor", async () => {
    const by = {
      created_at: "2026-12-01T00:00:00Z",
      via: null,
      actor: { id: 1, name: "alice", kind: "human" },
      task_id: 1,
    };
    const events = [
      ["commented", { body: "Good" }],
      ["attachment_deleted", { filename: "a.csv", size: 3 }],
      ["attachment_added", { filename: "a.csv", size: 3 }],
      ["restored", { with: { id: 4, title: "Release" } }],
      ["trashed", {}],
      ["confirmation_removed", {}],
      ["confirmed", {}],
      ["moved", { parent: { from: null, to: { id: 4, title: "Release" } } }],
      ["moved", { parent: { from: { id: 4, title: "Release" }, to: null } }],
      ["updated", { text: { from: 3, to: 4 } }],
      ["updated", { text: { from: 4, to: 4, ticked: true } }],
      ["updated", { title: { from: "A", to: "B" }, tags: { from: [], to: ["x"] } }],
      ["updated", { text: { from: 9, to: 0 } }],
      ["updated", { text: { from: 0, to: 9 } }],
      ["created", { title: "A" }],
    ].map(([type, changes], i) => ({ ...by, id: 20 - i, type, changes }));
    open("/projects/9/wiki/1#history", {
      shown: { old_texts: [11] },
      api: {
        "GET /api/tasks/1/history": ({ search }) =>
          search.get("part") ? { body: events.slice(0, 1), total: 1 } : { body: events, total: 15 },
        "GET /api/wiki/1/texts/11": () => ({ before: "Old", after: "What we sell." }),
      },
    });
    const history = within(await screen.findByRole("tabpanel", { name: /History/ }));
    await history.findByText("Created the page");
    const said = history.getAllByRole("listitem").map((li) => li.querySelector("p")?.textContent);
    expect(said).toEqual([
      "Commented",
      "Deleted the file “a.csv”",
      "Attached “a.csv” (3 B)",
      "Took it out of the trash with “Release”",
      "Moved it to the trash",
      "Took the confirmation back",
      "Confirmed the page",
      "Moved it to “Release”",
      "Moved it to “Top of the wiki”",
      "Changed the text",
      "Ticked or unticked a box",
      "Renamed it from “A” to “B”",
      "Removed the text",
      "Wrote the text",
      "Created the page",
    ]);
    expect(history.getAllByText("The text before was not kept")).toHaveLength(1);
    fireEvent.click(history.getByText("Show what changed"));
    fireEvent.click(await history.findByRole("button", { name: "Restore the old text" }));
    expect((await screen.findByLabelText<HTMLTextAreaElement>("Text", { selector: "textarea" })).value).toBe("Old");
    expect(where()).toBe("/projects/9/wiki/1#text");
    expect(within(screen.getByRole("region", { name: "Comments" })).getByText("Good")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(within(screen.getByRole("tabpanel", { name: "Text" })).getByText("What we sell.")).toBeTruthy();
  });

  it("shows what the PM would change of a page, and takes the answer there", async () => {
    const pages = [{ id: 7, title: "Words" }];
    const waits = makeProposal({ id: 3, project_id: 9, tool: "write_page", why: "The price is new", pages });
    const field = (name: string, before: string | null, after: string | null) => ({ name, before, after });
    const fields = [
      field("title", "Words", "Names"),
      field("text", "Prices\n\nIt costs 5", "Prices\n\nIt costs 6"),
      field("below", "Product", null),
      field("before", null, "Release"),
    ];
    const changes = [makeChange({ act: "change_page", page: 7, title: "Words", fields })];
    const { sent } = open("/projects/9/wiki/7", {
      api: {
        "GET /api/proposals": () => [waits],
        "GET /api/proposals/3": () => makeDetail(waits, { changes }),
        "POST /api/proposals/3/approve": () => ({ ...waits, state: "applied" }),
      },
    });
    const would = within(await screen.findByRole("list", { name: "What would change" }));
    const line = screen.getByRole("link", { name: "lead-bot proposes a change of a wiki page: waits for a person" });
    expect(line.getAttribute("href")).toBe("/projects/9/wiki/7#task-proposals");
    expect(would.getByRole("link", { name: "#7 Words" }).getAttribute("href")).toBe("/projects/9/wiki/7");
    expect(would.getByText("Names", { selector: "ins" })).toBeTruthy();
    expect(would.getByText("the top of the wiki")).toBeTruthy();
    expect(would.getByText("It costs 6", { selector: "ins *" })).toBeTruthy();
    expect(would.getByText("Release").closest("p")?.textContent).toBe("Right before: Release");
    expect(would.getByText("What changes in the text")).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await waitFor(() => expect(sent("POST", "/api/proposals/3/approve")).toBeTruthy());
  });

  it("leaves a page for the one above it when its trashing was approved there, and says so", async () => {
    const pages = [{ id: 5, title: "Server" }];
    const waits = makeProposal({ id: 3, project_id: 9, tool: "trash_page", why: "Old", pages });
    const changes = [makeChange({ act: "trash_page", page: 5, title: "Server" })];
    open("/projects/9/wiki/5", {
      api: {
        "GET /api/proposals": () => [waits],
        "GET /api/proposals/3": () => makeDetail(waits, { changes }),
        "POST /api/proposals/3/approve": () => ({ ...waits, pages: [], state: "applied" }),
      },
    });
    await screen.findByText("Moves to the trash");
    fireEvent.click(screen.getByRole("button", { name: "Approve" }));
    await title("Release");
    expect(where()).toBe("/projects/9/wiki/4");
    expect(screen.getByText("Approved: the changes are made")).toBeTruthy();
  });

  it("says who agreed to a change, and that a page would go to the trash", async () => {
    const pages = [{ id: 7, title: "Words" }];
    const waits = makeProposal({ id: 3, project_id: 9, tool: "trash_page", why: "Old", pages });
    const changes = [makeChange({ act: "trash_page", page: 7, title: "Words" })];
    const event = {
      ...{ id: 20, type: "updated", via: "assistant", created_at: "2026-12-20T09:00:00+00:00" },
      ...{ actor: { id: 5, name: "pm-bot", kind: "agent" } },
      changes: { title: { from: "Word", to: "Words" }, agreed_by: { id: 1, name: "alice", kind: "human" } },
    };
    open("/projects/9/wiki/7#history", {
      api: {
        "GET /api/proposals": () => [waits],
        "GET /api/proposals/3": () => makeDetail(waits, { changes }),
        "GET /api/tasks/7/history": () => ({ body: [event], total: 1 }),
      },
    });
    expect(await screen.findByText("Agreed to by alice")).toBeTruthy();
    expect(await screen.findByText("Moves to the trash")).toBeTruthy();
  });

  it("lists the pages inside one, and says when it has no text", async () => {
    open("/projects/9/wiki/4", {
      shown: { text: "", below: [{ ...makeTitle(5, "Server", 4), excerpt: "" }] },
    });
    const inside = within(await screen.findByRole("region", { name: "Pages inside" }));
    expect(inside.getByRole("link").textContent).toBe("#5Server1 page");
    expect(screen.getByText(/^Made by alice/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "No text. Add one…" }));
    expect(editor()).toBeTruthy();
  });

  it("goes to the project a page is in, and says when there is no such page", async () => {
    open("/projects/8/wiki/3#history", {
      api: {
        "GET /api/projects/8/wiki": () => [makeTitle(2, "Other")],
        "GET /api/projects/8/team": () => ({ lead: null, teammates: [] }),
      },
    });
    await waitFor(() => expect(where()).toBe("/projects/9/wiki/3#history"));
    expect(await title("Prices")).toBeTruthy();
  });

  it("says when a page or the project does not exist", async () => {
    open("/projects/9/wiki/99");
    expect(await screen.findByText("Page not found")).toBeTruthy();
    open("/projects/77/wiki");
    expect(await screen.findByText("Project not found")).toBeTruthy();
  });

  it("takes the place of the menu also while the form of a new page is open, and leaves it for that place", async () => {
    open("/projects/9/wiki/new?in=4");
    expect(await screen.findByRole("button", { name: "Place: Release" })).toBeTruthy();
    menuOf("Product");
    pick("New page inside");
    expect(await screen.findByRole("button", { name: "Place: Product" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(await title("Product")).toBeTruthy();
    expect(document.title).toBe("Product · Orylunex");
  });

  it("saves tags over another change of the page, but asks before it replaces the tags of somebody else", async () => {
    const edits: unknown[] = [];
    const now = { version: 2, tags: ["old"] };
    open("/projects/9/wiki/1", {
      shown: { tags: ["old"], version: 1 },
      api: {
        "PATCH /api/wiki/1": ({ body }) => {
          edits.push(body);
          if ((body as Page).version === now.version) return makePage(now);
          return { status: 409, body: { detail: "x", code: "version_conflict", current: makePage(now) } };
        },
      },
    });
    await title("Product");
    const save = (tags: string) => {
      fireEvent.change(screen.getByLabelText("Tags"), { target: { value: tags } });
      fireEvent.click(screen.getByRole("button", { name: "Save" }));
    };
    fireEvent.click(screen.getByRole("button", { name: "Edit tags" }));
    save("mine");
    expect(await screen.findByText("Tags saved")).toBeTruthy();
    now.version = 5;
    now.tags = ["theirs"];
    fireEvent.click(screen.getByRole("button", { name: "Edit tags" }));
    save("mine");
    expect(await screen.findByText(/changed them to “theirs”/)).toBeTruthy();
    save("mine");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(edits.map((e) => (e as Page).version)).toEqual([1, 2, 1, 5]);
  });

  it("finds a page whose project is gone in the one it was restored to", async () => {
    open("/projects/77/wiki/3", {
      api: { "GET /api/mentions/pages": () => [{ id: 3, title: "Prices", project_id: 9, in_trash: false }] },
    });
    expect(await title("Prices")).toBeTruthy();
    expect(where()).toBe("/projects/9/wiki/3");
  });
});
