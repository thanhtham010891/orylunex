import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { keys } from "../../shared/api/keys";
import { fakeApi, renderApp } from "../../shared/test/render";
import { AccountPanel } from "./AccountPanel";
import { JoinForm } from "./JoinForm";
import { PeopleList } from "./PeopleList";
import { makePerson, makeSession } from "./testing";
import { newPasswordProblem, passwordProblem } from "./types";

const PHRASE = "correct horse battery";
const type = (label: string, value: string) => fireEvent.change(screen.getByLabelText(label), { target: { value } });
const assign = vi.fn();

beforeEach(() => {
  assign.mockClear();
  vi.stubGlobal("location", { ...window.location, hash: "", pathname: "/join", origin: "http://test", assign });
});

describe("the rules of a password", () => {
  it("are those of the server", () => {
    expect(passwordProblem("x".repeat(11), "me")).toBe("A password has 12 to 128 characters.");
    expect(passwordProblem("x".repeat(129), "me")).toBe("A password has 12 to 128 characters.");
    expect(passwordProblem("Alice-the-Admin", "alice-the-admin")).toBe("A password cannot be your name.");
    expect(passwordProblem("x".repeat(12), "me")).toBe("");
    expect(newPasswordProblem(PHRASE, "another", "me")).toBe("The two passwords are not the same.");
  });
});

describe("AccountPanel", () => {
  const session: [readonly unknown[], unknown][] = [[keys.session, makeSession()]];

  it("changes the password by giving the current one", async () => {
    const answers = [{ status: 409, body: { detail: "x", code: "wrong_password" } }, { status: 204 }];
    const calls = fakeApi({ "PUT /api/session/password": () => answers.shift() });
    renderApp(<AccountPanel />, { data: session });
    const send = () => fireEvent.click(screen.getByRole("button", { name: "Change password" }));
    type("Current password", "old");
    type("New password", "short");
    type("The same password again", "short");
    send();
    expect(screen.getByText("A password has 12 to 128 characters.")).toBeTruthy();
    expect(calls).toEqual([]);
    type("New password", PHRASE);
    type("The same password again", PHRASE);
    send();
    expect((await screen.findByRole("alert")).textContent).toBe("The current password is wrong.");
    send();
    expect(await screen.findByText("Password changed: your other sessions have ended")).toBeTruthy();
    expect(calls[1]?.body).toEqual({ current: "old", new: PHRASE });
    expect(screen.getByLabelText<HTMLInputElement>("Current password").value).toBe("");
  });

  it("signs out, also of a session that is over", async () => {
    localStorage.setItem("orylunex.key", "k1");
    fakeApi({ "DELETE /api/session": () => ({ status: 401, body: { code: "signed_out" } }) });
    renderApp(<AccountPanel />, { data: session });
    fireEvent.click(screen.getByRole("button", { name: "Sign out" }));
    await waitFor(() => expect(assign).toHaveBeenCalledWith("/"));
    expect(localStorage.getItem("orylunex.key")).toBeNull();
  });
});

describe("JoinForm", () => {
  it("makes a member of an invite link, and says when the name is taken or the link is gone", async () => {
    window.location.hash = "#invite-abc";
    const replace = vi.spyOn(window.history, "replaceState");
    const answers = [
      { status: 409, body: { detail: "x", code: "actor_name_taken", name: "bob" } },
      { status: 409, body: { detail: "x", code: "link_gone" } },
      { ...makeSession({ id: 2, name: "bob", access: "member" }), key: "k9" },
    ];
    const calls = fakeApi({ "POST /api/join/check": () => ({ status: 204 }), "POST /api/join": () => answers.shift() });
    renderApp(<JoinForm />);
    expect(replace).toHaveBeenCalledWith(window.history.state, "", "/join");
    await screen.findByLabelText("Name");
    type("Name", " bob ");
    type("New password", PHRASE);
    type("The same password again", PHRASE);
    const send = () => fireEvent.click(screen.getByRole("button", { name: "Join" }));
    send();
    expect(await screen.findByText("'bob' is already taken: choose another name.")).toBeTruthy();
    send();
    expect(await screen.findByText("This link no longer works: ask for a new one.")).toBeTruthy();
    send();
    await waitFor(() => expect(assign).toHaveBeenCalledWith("/"));
    expect(calls.at(-1)?.body).toEqual({ secret: "invite-abc", name: "bob", password: PHRASE });
    expect(localStorage.getItem("orylunex.key")).toBe("k9");
    localStorage.clear();
    replace.mockRestore();
  });

  it("asks no name for a new password", async () => {
    window.location.hash = "#reset-abc";
    fakeApi({ "POST /api/join/check": () => ({ status: 204 }) });
    renderApp(<JoinForm />);
    expect(screen.getByRole("heading", { name: "Set a new password" })).toBeTruthy();
    expect(await screen.findByLabelText("New password")).toBeTruthy();
    expect(screen.queryByLabelText("Name")).toBeNull();
  });

  it("says a link no longer works as soon as it is opened, before anything is typed", async () => {
    window.location.hash = "#invite-old";
    const calls = fakeApi({
      "POST /api/join/check": () => ({ status: 409, body: { detail: "x", code: "link_gone" } }),
    });
    renderApp(<JoinForm />);
    expect(await screen.findByText("This link no longer works: ask for a new one.")).toBeTruthy();
    expect(screen.queryByLabelText("New password")).toBeNull();
    expect(calls.map((c) => [c.method, c.path, c.body])).toEqual([
      ["POST", "/api/join/check", { secret: "invite-old" }],
    ]);
  });

  it("says when the address has lost its secret", () => {
    renderApp(<JoinForm />);
    expect(screen.getByText(/Open the link you were given again/)).toBeTruthy();
    expect(screen.queryByLabelText("New password")).toBeNull();
  });
});

describe("PeopleList", () => {
  const bob = makePerson({ id: 2, name: "bob", access: "member", version: 4 });
  const link = {
    id: 7,
    kind: "invite",
    person: null,
    created_at: "2026-12-10T09:00:00+00:00",
    expires_at: "2026-12-17T09:00:00+00:00",
  };
  const setup = (routes: Parameters<typeof fakeApi>[0] = {}) => {
    const calls = fakeApi({
      "GET /api/actors": () => [
        { ...makePerson(), kind: "human" },
        { ...bob, kind: "human" },
        { id: 3, name: "dev-bot", kind: "agent" },
      ],
      "GET /api/people/links": () => [link],
      ...routes,
    });
    renderApp(<PeopleList />, { data: [[keys.session, makeSession()]] });
    return calls;
  };
  const row = async (name: string) => {
    const list = await screen.findByRole("list", { name: "People" });
    const found = within(list)
      .getAllByRole("listitem")
      .find((li) => li.textContent?.includes(name));
    if (!found) throw new Error(`no row of ${name}`);
    return within(found);
  };

  it("lists the people, not the agents, and says which one is you", async () => {
    setup();
    expect((await row("alice")).getByText("you")).toBeTruthy();
    expect((await row("bob")).queryByText("you")).toBeNull();
    expect(screen.queryByText("dev-bot")).toBeNull();
  });

  it("shows a new invite link once, whole, and withdraws an open one", async () => {
    const calls = setup({
      "POST /api/people/links": () => ({ status: 201, body: { ...link, url_path: "/join#invite-s" } }),
      "DELETE /api/people/links/7": () => ({ status: 204 }),
    });
    fireEvent.click(await screen.findByRole("button", { name: "Invite" }));
    expect((await screen.findByLabelText<HTMLInputElement>("Link")).value).toBe("http://test/join#invite-s");
    fireEvent.click(screen.getByRole("button", { name: "Done" }));
    await waitFor(() => expect(screen.queryByLabelText("Link")).toBeNull());
    fireEvent.click(await screen.findByRole("button", { name: /^Withdraw:/ }));
    expect(calls.some((c) => c.method === "DELETE")).toBe(false); // asks first
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Withdraw" }));
    expect(await screen.findByText("Link withdrawn")).toBeTruthy();
    expect(calls.some((c) => c.method === "DELETE")).toBe(true);
  });

  it("says that the tokens an admin saw still work, when they are one no more", async () => {
    setup({
      "GET /api/actors": () => [
        { ...makePerson(), kind: "human" },
        { ...bob, access: "admin", kind: "human" },
      ],
      "PATCH /api/people/2": () => bob,
    });
    const bobs = await row("bob");
    fireEvent.click(bobs.getAllByRole("button", { name: "Disable", hidden: true })[0] as HTMLElement);
    expect(screen.getByRole("dialog").textContent).toContain("Give new tokens to the agents they set up");
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Cancel" }));
    vi.useFakeTimers({ shouldAdvanceTime: true });
    try {
      fireEvent.click(bobs.getByRole("button", { name: "Make a member", hidden: true }));
      const said = await screen.findByText(/^bob is a member now. Give new tokens/);
      await act(() => vi.advanceTimersByTimeAsync(60_000));
      expect(said.isConnected).toBe(true); // it stays until it is read
    } finally {
      vi.useRealTimers();
    }
  });

  it("changes a person on the version shown", async () => {
    const calls = setup({ "PATCH /api/people/2": () => bob });
    const bobs = await row("bob");
    fireEvent.click(bobs.getByRole("button", { name: "Make an admin", hidden: true }));
    expect(await screen.findByText("bob is an admin now")).toBeTruthy();
    const [disable] = bobs.getAllByRole("button", { name: "Disable", hidden: true }); // then the one of the dialog
    if (disable) fireEvent.click(disable);
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Disable" }));
    expect(await screen.findByText("bob can no longer sign in")).toBeTruthy();
    fireEvent.click(bobs.getByRole("button", { name: "Rename", hidden: true }));
    type("Name", "robert");
    fireEvent.click(bobs.getByRole("button", { name: "Save" }));
    expect(await screen.findByText("bob is robert now")).toBeTruthy();
    await waitFor(() => expect(bobs.queryByRole("button", { name: "Save" })).toBeNull());
    expect(calls.filter((c) => c.method === "PATCH").map((c) => c.body)).toEqual([
      { version: 4, access: "admin" },
      { version: 4, disabled: true },
      { version: 4, name: "robert" },
    ]);
  });

  it("says why the last admin stays one, and offers them no password link", async () => {
    setup({
      "PATCH /api/people/1": () => ({ status: 409, body: { detail: "x", code: "last_admin", name: "alice" } }),
    });
    const mine = await row("alice");
    expect(mine.queryByRole("button", { name: "New password link", hidden: true })).toBeNull();
    fireEvent.click(mine.getByRole("button", { name: "Make a member", hidden: true }));
    expect(await screen.findByText("alice is the last active admin: make another person admin first.")).toBeTruthy();
  });

  it("shows a new link as soon as it is there, and makes no second one meanwhile", async () => {
    setup({
      "POST /api/people/links": () => ({
        status: 201,
        body: { ...link, kind: "reset", person: { id: 2, name: "bob" }, url_path: "/join#reset-s" },
      }),
    });
    const answered = globalThis.fetch;
    let answer = () => {};
    const held = new Promise<void>((done) => (answer = done));
    const reset = (await row("bob")).getByRole<HTMLButtonElement>("button", {
      name: "New password link",
      hidden: true,
    });
    let made = false;
    vi.stubGlobal("fetch", async (path: string, init: RequestInit = {}) => {
      if (init.method === "POST") {
        await held;
        made = true;
      } else if (made) await new Promise(() => {}); // the lists take for ever
      return answered(path, init);
    });
    fireEvent.click(reset);
    await waitFor(() => expect(reset.disabled).toBe(true));
    answer();
    expect(await screen.findByRole("heading", { name: "New password for bob" })).toBeTruthy();
    // Not copied, over plain http: the address is selected, to be copied by hand.
    vi.stubGlobal("navigator", { ...navigator, clipboard: undefined });
    fireEvent.click(screen.getByRole("button", { name: "Copy" }));
    const address = screen.getByLabelText<HTMLInputElement>("Link");
    expect([address.selectionStart, address.selectionEnd]).toEqual([0, address.value.length]);
    vi.unstubAllGlobals();
  });

  it("makes a new password link for a member", async () => {
    const calls = setup({
      "POST /api/people/links": () => ({
        status: 201,
        body: { ...link, kind: "reset", person: { id: 2, name: "bob" }, url_path: "/join#reset-s" },
      }),
    });
    fireEvent.click((await row("bob")).getByRole("button", { name: "New password link", hidden: true }));
    expect(await screen.findByRole("heading", { name: "New password for bob" })).toBeTruthy();
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ kind: "reset", person_id: 2 });
  });
});
