import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { Inbox, type InboxItem } from "./Inbox";

const item = (key: string, gone = false): InboxItem => ({
  key,
  kind: "Question",
  icon: "message",
  at: "2026-12-10T09:00:00+00:00",
  title: `Title ${key}`,
  gone,
  pane: <input aria-label={`Answer ${key}`} />,
});
const box = (key: string) => screen.queryByRole<HTMLInputElement>("textbox", { name: `Answer ${key}` });
const row = (key: string) => screen.getByRole("button", { name: new RegExp(`Title ${key}`) });

describe("Inbox", () => {
  it("opens each in its place, the first at once, and keeps what was written in one that is closed", () => {
    render(<Inbox items={[item("a", true), item("b"), item("c")]} />);
    expect([box("a"), !!box("b"), box("c")]).toEqual([null, true, null]);
    fireEvent.change(box("b") as HTMLElement, { target: { value: "half" } });
    fireEvent.click(row("c"));
    expect([!!box("b"), !!box("c")]).toEqual([true, true]);
    fireEvent.click(row("b"));
    expect(box("b")).toBeNull();
    expect(row("b").getAttribute("aria-expanded")).toBe("false");
    fireEvent.click(row("b"));
    expect(box("b")?.value).toBe("half");
  });

  it("opens and closes none by itself once it is answered", () => {
    const { rerender } = render(<Inbox items={[item("a"), item("b")]} />);
    rerender(<Inbox items={[item("a", true), item("b")]} />);
    expect([!!box("a"), box("b")]).toEqual([true, null]);
    expect(row("a").textContent).toContain("No longer waits");
  });

  it("brings one that is opened low on the screen to its top, and moves for no other", () => {
    render(<Inbox items={[item("a"), item("b"), item("c")]} />);
    const into = ["b", "c"].map((key, i) => {
      const card = row(key).closest("li") as HTMLElement;
      card.getBoundingClientRect = () => ({ top: window.innerHeight * (i ? 0.9 : 0.2) }) as DOMRect;
      return (card.scrollIntoView = vi.fn());
    });
    for (const key of ["b", "c", "b"]) fireEvent.click(row(key));
    expect(into.map((f) => f.mock.calls.length)).toEqual([0, 1]);
  });
});
