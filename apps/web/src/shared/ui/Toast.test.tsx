import { act, fireEvent, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { CONFLICT_TEXT } from "../api/errors";
import { ApiError } from "../api/http";
import { renderApp } from "../test/render";
import { MAX_TOASTS, useActionToast, useToast } from "./Toast";

function Action({ action, onDone }: { action: () => Promise<number>; onDone: (ok: boolean) => void }) {
  const { run } = useActionToast();
  return (
    <button type="button" onClick={() => void run(action, (n) => `Saved ${n}`).then(onDone)}>
      Go
    </button>
  );
}

describe("useActionToast", () => {
  it("shows the success text of an action and resolves to true", async () => {
    const results: boolean[] = [];
    renderApp(<Action action={() => Promise.resolve(3)} onDone={(ok) => results.push(ok)} />);
    fireEvent.click(screen.getByRole("button", { name: "Go" }));
    expect(await screen.findByText("Saved 3")).toBeTruthy();
    expect(results).toEqual([true]);
  });

  it("shows the text of describeError, not the server's, and resolves to false", async () => {
    const results: boolean[] = [];
    const conflict = new ApiError("Task 4 was changed by someone else", 409, "version_conflict", {});
    renderApp(<Action action={() => Promise.reject(conflict)} onDone={(ok) => results.push(ok)} />);
    fireEvent.click(screen.getByRole("button", { name: "Go" }));
    expect(await screen.findByText(CONFLICT_TEXT)).toBeTruthy();
    expect(screen.queryByText(/someone else/)).toBeNull();
    expect(results).toEqual([false]);
  });
});

describe("a toast", () => {
  afterEach(() => {
    vi.useRealTimers();
  });

  function Show() {
    const toast = useToast();
    return (
      <button type="button" onClick={() => toast("Moved to trash", { duration: 1000 })}>
        Show
      </button>
    );
  }
  const show = () => {
    renderApp(<Show />);
    fireEvent.click(screen.getByRole("button", { name: "Show" }));
  };
  const wait = (ms: number) => {
    act(() => {
      vi.advanceTimersByTime(ms);
    });
  };

  it("goes away by itself, but not while the focus is in it", () => {
    vi.useFakeTimers();
    show();
    const dismiss = screen.getByRole("button", { name: "Dismiss" });
    fireEvent.focus(dismiss);
    wait(5000);
    expect(screen.queryByText("Moved to trash")).not.toBeNull();
    fireEvent.blur(dismiss);
    wait(999);
    expect(screen.queryByText("Moved to trash")).not.toBeNull();
    wait(1);
    expect(screen.queryByText("Moved to trash")).toBeNull();
  });

  it("of an error stays until it is dismissed, so it can be read", () => {
    vi.useFakeTimers();
    function Fail() {
      const toast = useToast();
      return (
        <button type="button" onClick={() => toast("Could not save", { type: "error" })}>
          Fail
        </button>
      );
    }
    renderApp(<Fail />);
    fireEvent.click(screen.getByRole("button", { name: "Fail" }));
    wait(60_000);
    expect(screen.queryByText("Could not save")).not.toBeNull();
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(screen.queryByText("Could not save")).toBeNull();
  });

  it("can be dismissed", () => {
    show();
    fireEvent.click(screen.getByRole("button", { name: "Dismiss" }));
    expect(screen.queryByText("Moved to trash")).toBeNull();
  });

  it("of the same error shows once, and at most a few stay", () => {
    function Errors() {
      const toast = useToast();
      return (
        <>
          <button type="button" onClick={() => toast("Offline", { type: "error" })}>
            Same
          </button>
          <button type="button" onClick={() => toast(`Error ${Math.random()}`, { type: "error" })}>
            Other
          </button>
        </>
      );
    }
    renderApp(<Errors />);
    for (let i = 0; i < 3; i++) fireEvent.click(screen.getByRole("button", { name: "Same" }));
    expect(screen.getAllByText("Offline")).toHaveLength(1);
    for (let i = 0; i < 10; i++) fireEvent.click(screen.getByRole("button", { name: "Other" }));
    expect(screen.getAllByRole("button", { name: "Dismiss" })).toHaveLength(MAX_TOASTS);
    expect(screen.queryByText("Offline")).toBeNull(); // the oldest went first
  });
});

describe("toasts for screen readers", () => {
  function Both() {
    const toast = useToast();
    return (
      <button
        type="button"
        onClick={() => {
          toast("Saved");
          toast("Could not save", { type: "error" });
        }}
      >
        Both
      </button>
    );
  }

  it("say an error at once, and the rest when the reader is free", () => {
    renderApp(<Both />);
    fireEvent.click(screen.getByRole("button", { name: "Both" }));
    expect(screen.getByRole("alert").textContent).toContain("Could not save");
    const status = screen.getByRole("status");
    expect(status.textContent).toContain("Saved");
    expect(status.textContent).not.toContain("Could not save");
  });
});
