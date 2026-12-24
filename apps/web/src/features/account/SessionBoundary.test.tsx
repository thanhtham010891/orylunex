import { fireEvent, screen, waitFor } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { request } from "../../shared/api/http";
import { keepSignInKey } from "../../shared/api/signInKey";
import { fakeApi, renderApp } from "../../shared/test/render";
import { SessionBoundary } from "./SessionBoundary";
import { makeSession } from "./testing";

const OUT = { status: 401, body: { detail: "Sign in to go on", code: "signed_out" } };
const SETUP = { status: 401, body: { detail: "No admin", code: "setup_required" } };

function Draft() {
  const [text, setText] = useState("");
  return <input aria-label="Draft" value={text} onChange={(e) => setText(e.target.value)} />;
}

const app = (
  <SessionBoundary>
    <Draft />
  </SessionBoundary>
);

function signIn(name: string) {
  fireEvent.change(screen.getByLabelText("Name"), { target: { value: name } });
  fireEvent.change(screen.getByLabelText("Password"), { target: { value: "a long enough phrase" } });
  fireEvent.click(screen.getByRole("button", { name: "Sign in" }));
}

describe("SessionBoundary", () => {
  const reload = vi.fn();
  beforeEach(() => {
    keepSignInKey(null);
    reload.mockClear();
    vi.stubGlobal("location", { ...window.location, reload });
  });
  afterEach(() => {
    keepSignInKey(null);
    vi.useRealTimers();
  });

  it("shows the app to whoever is signed in", async () => {
    fakeApi({ "GET /api/session": () => makeSession() });
    renderApp(app);
    expect(await screen.findByLabelText("Draft")).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("asks to sign in first, says why it was refused, and then shows the app", async () => {
    const answers = [
      { status: 401, body: { detail: "x", code: "sign_in_failed" } },
      { status: 429, body: { detail: "x", code: "too_many_attempts" } },
      { status: 503, body: { detail: "x", code: "busy" } },
      { ...makeSession(), key: "k1" },
    ];
    const calls = fakeApi({
      "GET /api/session": () => (localStorage.getItem("orylunex.key") ? makeSession() : OUT),
      "POST /api/session": () => answers.shift(),
    });
    renderApp(app);
    expect(await screen.findByRole("dialog", { name: "Sign in" })).toBeTruthy();
    expect(screen.queryByLabelText("Draft")).toBeNull();
    for (const text of [
      "The name or the password is wrong.",
      "Too many attempts from this address: wait a minute, then try again.",
      "Orylunex is checking other passwords: try again in a moment.",
    ]) {
      signIn("alice");
      expect(await screen.findByText(text)).toBeTruthy();
    }
    signIn("alice");
    expect(await screen.findByLabelText("Draft")).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
    expect(calls.find((c) => c.method === "POST")?.body).toEqual({ name: "alice", password: "a long enough phrase" });
    expect(localStorage.getItem("orylunex.key")).toBe("k1");
  });

  it("keeps the page under the overlay, and goes on when the same person signs in again", async () => {
    let open = true;
    fakeApi({
      "GET /api/session": () => (open ? makeSession() : OUT),
      "GET /api/tasks": () => (open ? [] : OUT),
      "POST /api/session": () => {
        open = true;
        return { ...makeSession(), key: "k2" };
      },
    });
    renderApp(app);
    fireEvent.change(await screen.findByLabelText("Draft"), { target: { value: "Half a thought" } });
    open = false;
    await request("/api/tasks").catch(() => undefined);
    const overlay = await screen.findByRole("dialog", { name: "Sign in again" });
    expect(overlay.textContent).toContain(
      "Your session has ended. Sign in to go on: what you typed on this page is kept if you sign in as the same person.",
    );
    expect(screen.getByLabelText<HTMLInputElement>("Name").value).toBe("alice");
    signIn("alice");
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(screen.getByLabelText<HTMLInputElement>("Draft").value).toBe("Half a thought");
    expect(reload).not.toHaveBeenCalled();
  });

  it("loads the page again, without the draft, when another person signs in", async () => {
    fakeApi({
      "GET /api/session": () => makeSession(),
      "GET /api/tasks": () => OUT,
      "POST /api/session": () => ({ ...makeSession({ id: 2, name: "bob" }), key: "k2" }),
    });
    renderApp(app);
    await screen.findByLabelText("Draft");
    await request("/api/tasks").catch(() => undefined);
    await screen.findByRole("dialog", { name: "Sign in again" });
    signIn("bob");
    await waitFor(() => expect(reload).toHaveBeenCalled());
    expect(screen.queryByLabelText("Draft")).toBeNull();
  });

  it("follows another tab: the same person goes on, another one loads the page again", async () => {
    let session: unknown = makeSession();
    fakeApi({ "GET /api/session": () => session });
    renderApp(app);
    await screen.findByLabelText("Draft");
    const otherTab = () => window.dispatchEvent(new StorageEvent("storage", { key: "orylunex.key" }));
    session = OUT;
    otherTab();
    expect(await screen.findByRole("dialog", { name: "Sign in again" })).toBeTruthy();
    session = makeSession();
    otherTab();
    await waitFor(() => expect(screen.queryByRole("dialog")).toBeNull());
    expect(reload).not.toHaveBeenCalled();
    session = makeSession({ id: 2, name: "bob" });
    otherTab();
    await waitFor(() => expect(reload).toHaveBeenCalled());
  });

  it("gives the command that sets the admin up, and goes on once it has run", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let session: unknown = SETUP;
    fakeApi({ "GET /api/session": () => session });
    const writeText = vi.fn().mockResolvedValue(undefined);
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    renderApp(app);
    expect(await screen.findByText("orylunex account setup")).toBeTruthy();
    expect(
      screen.getByText(/^Orylunex has no admin yet\. .* with the same --db or ORYLUNEX_DB as orylunex serve/),
    ).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "Copy" }));
    expect(writeText).toHaveBeenCalledWith("orylunex account setup");
    session = OUT;
    await vi.advanceTimersByTimeAsync(3_100);
    expect(await screen.findByRole("dialog", { name: "Sign in" })).toBeTruthy();
  });

  it("says when the server cannot be reached", async () => {
    fakeApi({ "GET /api/session": () => ({ status: 500, body: null }) });
    renderApp(app);
    expect(await screen.findByText("The server could not finish this. Try again in a moment.")).toBeTruthy();
  });
});
