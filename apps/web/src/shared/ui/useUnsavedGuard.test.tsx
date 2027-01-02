import { act, fireEvent, screen } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeAll, describe, expect, it, vi } from "vitest";
import { Link } from "react-router";
import { listenBeforeRouter, mayLeave } from "../lib/popGuard";
import { renderApp } from "../test/render";
import { useUnsavedGuard } from "./useUnsavedGuard";

function Page({ dirty }: { dirty: boolean }) {
  return (
    <>
      <Link to="/inbox">Inbox</Link>
      {useUnsavedGuard(dirty)}
    </>
  );
}
const open = (dirty: boolean) => renderApp(<Page dirty={dirty} />, { route: "/form", path: "/form" });
const follow = (init = {}) => fireEvent.click(screen.getByRole("link", { name: "Inbox" }), init);
const landed = () => screen.queryByTestId("landed")?.textContent;

describe("useUnsavedGuard", () => {
  it("lets a link through when nothing changed", () => {
    open(false);
    follow();
    expect(landed()).toBe("/inbox");
  });

  it("stays on the page until the user chooses to leave", () => {
    open(true);
    follow();
    expect(landed()).toBeUndefined();
    fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
    expect(landed()).toBeUndefined();
    follow();
    fireEvent.click(screen.getByRole("button", { name: "Leave" }));
    expect(landed()).toBe("/inbox");
  });

  it("asks also for a form that is hidden meanwhile", () => {
    renderApp(
      <div hidden>
        <Page dirty />
      </div>,
      { route: "/form", path: "/form" },
    );
    fireEvent.click(screen.getByText("Inbox"));
    expect(screen.getByRole("dialog", { name: "Leave without saving?" })).toBeTruthy();
  });

  it("asks once when several parts of a page have changes, and goes on asking for the one left", () => {
    function Parts({ first }: { first: boolean }) {
      const [second, setSecond] = useState(true);
      return (
        <>
          <button onClick={() => setSecond(false)}>Save second</button>
          <Page dirty={first} />
          {useUnsavedGuard(second)}
        </>
      );
    }
    renderApp(<Parts first />, { route: "/form", path: "/form" });
    follow();
    expect(screen.getAllByRole("button", { name: "Keep editing" })).toHaveLength(1);
    fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
    fireEvent.click(screen.getByRole("button", { name: "Save second" }));
    follow();
    expect(landed()).toBeUndefined();
    fireEvent.click(screen.getByRole("button", { name: "Leave" }));
    expect(landed()).toBe("/inbox");
  });

  it("does not ask for a link opened in another tab", () => {
    open(true);
    follow({ metaKey: true });
    expect(screen.queryByRole("button", { name: "Leave" })).toBeNull();
  });

  it("asks before the tab closes only when something changed", () => {
    const closing = () => {
      const event = new Event("beforeunload", { cancelable: true });
      window.dispatchEvent(event);
      return event.defaultPrevented;
    };
    const { unmount } = open(true);
    expect(closing()).toBe(true);
    unmount();
    expect(closing()).toBe(false);
  });
});

// The order of the listeners, the guard's before the router's, is the browser's: e2e/forms.spec.ts covers it.
describe("useUnsavedGuard on Back", () => {
  beforeAll(listenBeforeRouter);
  afterEach(() => {
    vi.restoreAllMocks();
    window.history.replaceState(null, "");
  });

  /** The browser moved to the history entry at `idx`; returns whether the router would hear of it. */
  function moveTo(idx: number) {
    const router = vi.fn();
    window.addEventListener("popstate", router);
    fireEvent(window, new PopStateEvent("popstate", { state: { idx } }));
    window.removeEventListener("popstate", router);
    return router.mock.calls.length > 0;
  }

  function openAt(idx: number, dirty: boolean) {
    window.history.replaceState({ idx }, "");
    const go = vi.spyOn(window.history, "go").mockImplementation(() => undefined);
    open(dirty);
    return go;
  }

  it("returns to the form and asks, then goes back when the user leaves", () => {
    const go = openAt(3, true);
    expect(moveTo(2)).toBe(false);
    expect(go).toHaveBeenLastCalledWith(1);
    expect(moveTo(3)).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Leave" }));
    expect(go).toHaveBeenLastCalledWith(-1);
    expect(moveTo(2)).toBe(true);
  });

  it("asks again after the user kept editing", () => {
    const go = openAt(3, true);
    moveTo(2);
    moveTo(3);
    fireEvent.click(screen.getByRole("button", { name: "Keep editing" }));
    expect(moveTo(4)).toBe(false);
    expect(go).toHaveBeenLastCalledWith(-1);
    expect(screen.getByRole("button", { name: "Leave" })).toBeTruthy();
  });

  it("still holds Back for one part of the page after another is saved", () => {
    function Parts() {
      const [second, setSecond] = useState(true);
      return (
        <>
          <button onClick={() => setSecond(false)}>Save second</button>
          {useUnsavedGuard(true)}
          {useUnsavedGuard(second)}
        </>
      );
    }
    window.history.replaceState({ idx: 3 }, "");
    const go = vi.spyOn(window.history, "go").mockImplementation(() => undefined);
    renderApp(<Parts />);
    fireEvent.click(screen.getByRole("button", { name: "Save second" }));
    expect(moveTo(2)).toBe(false);
    expect(go).toHaveBeenLastCalledWith(1);
  });

  it("leaves Back to the router when nothing changed", () => {
    const go = openAt(3, false);
    expect(moveTo(2)).toBe(true);
    expect(go).not.toHaveBeenCalled();
  });

  it("asks for a navigation that a key or Find starts, and goes there itself", () => {
    const { unmount } = open(true);
    let may = true;
    act(() => void (may = mayLeave("/tasks/new")));
    expect(may).toBe(false);
    fireEvent.click(screen.getByRole("button", { name: "Leave" }));
    expect(landed()).toBe("/tasks/new");
    unmount();
    open(false);
    expect(mayLeave("/tasks/new")).toBe(true);
  });
});
