import { fireEvent, screen } from "@testing-library/react";
import { useState } from "react";
import { Link, useLocation } from "react-router";
import { describe, expect, it, vi } from "vitest";
import { renderApp } from "../shared/test/render";
import { Shortcuts } from "./Shortcuts";

function Page({ fields = true, onFind = () => undefined }: { fields?: boolean; onFind?: () => void }) {
  const [open, setOpen] = useState(false);
  return (
    <>
      {fields && (
        <>
          <input aria-label="Search" aria-keyshortcuts="/" />
          <Link to="/the-link-of-the-page" aria-keyshortcuts="n">
            Add task
          </Link>
          <input type="checkbox" aria-label="Done" />
        </>
      )}
      <Shortcuts open={open} onOpen={setOpen} onFind={onFind} />
    </>
  );
}
function Address() {
  const { pathname, search } = useLocation();
  return <p data-testid="address">{pathname + search}</p>;
}
const focused = () => document.activeElement?.getAttribute("aria-label");

describe("Shortcuts", () => {
  it("open the finder with Ctrl+K or Cmd+K, also while typing", () => {
    const onFind = vi.fn();
    renderApp(<Page onFind={onFind} />);
    const search = screen.getByLabelText("Search");
    search.focus();
    expect(fireEvent.keyDown(search, { key: "k", ctrlKey: true })).toBe(false);
    expect(fireEvent.keyDown(document.body, { key: "K", metaKey: true })).toBe(false);
    expect(onFind).toHaveBeenCalledTimes(2);
    expect(fireEvent.keyDown(document.body, { key: "k" })).toBe(true);
    expect(fireEvent.keyDown(document.body, { key: "k", ctrlKey: true, shiftKey: true })).toBe(true);
    expect(onFind).toHaveBeenCalledTimes(2);
  });

  it("focus the search box, and type nothing in it", () => {
    renderApp(<Page />);
    // fireEvent returns false when the default action, typing the character, was prevented.
    expect(fireEvent.keyDown(document.body, { key: "/" })).toBe(false);
    expect(focused()).toBe("Search");
  });

  it("follow the page's Add task link on n, so a task of a project starts in it", async () => {
    renderApp(<Page />, { route: "/projects/3/tasks", path: "/projects/:projectId/tasks" });
    screen.getByLabelText("Done").focus();
    expect(fireEvent.keyDown(screen.getByLabelText("Done"), { key: "n" })).toBe(false);
    // Where the link goes, not the form of a task without a project.
    expect((await screen.findByTestId("landed")).textContent).toBe("/the-link-of-the-page");
  });

  it("are off while typing and with Ctrl, Cmd or Alt", () => {
    renderApp(<Page />);
    const search = screen.getByLabelText("Search");
    search.focus();
    for (const key of ["n", "/", "?"]) expect(fireEvent.keyDown(search, { key })).toBe(true);
    expect(focused()).toBe("Search");
    search.blur();
    for (const held of ["ctrlKey", "metaKey", "altKey"])
      expect(fireEvent.keyDown(document.body, { key: "n", [held]: true })).toBe(true);
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("list themselves on ?, and wait while a dialog is open", async () => {
    renderApp(<Page />);
    fireEvent.keyDown(document.body, { key: "?" });
    // The list's code loads when first asked for.
    expect(await screen.findByRole("dialog", { name: "Keyboard shortcuts" }, { timeout: 4000 })).toBeTruthy();
    expect(fireEvent.keyDown(document.body, { key: "n" })).toBe(true);
    fireEvent.click(screen.getByRole("button", { name: "Close" }));
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("open the task form in the project shown, on a page without an Add task link", () => {
    renderApp(
      <>
        <Page fields={false} />
        <Address />
      </>,
      { route: "/activity?project=3" },
    );
    fireEvent.keyDown(document.body, { key: "n" });
    expect(screen.getByTestId("address").textContent).toBe("/tasks/new?project=3");
  });

  it("open the task form on a page without an Add task link, and leave / to the browser", async () => {
    renderApp(<Page fields={false} />, { route: "/trash", path: "/trash" });
    expect(fireEvent.keyDown(document.body, { key: "/" })).toBe(true);
    fireEvent.keyDown(document.body, { key: "n" });
    expect((await screen.findByTestId("landed")).textContent).toBe("/tasks/new");
  });
});
