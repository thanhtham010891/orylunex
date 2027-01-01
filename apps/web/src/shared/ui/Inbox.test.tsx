import { fireEvent, render, screen } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { Inbox, type InboxItem } from "./Inbox";

const item = (key: string, gone = false): InboxItem => ({
  key,
  kind: "Question",
  at: "2026-12-10T09:00:00+00:00",
  title: `Title ${key}`,
  gone,
  pane: <input aria-label={`Answer ${key}`} />,
});
const box = (key: string) => screen.queryByRole<HTMLInputElement>("textbox", { name: `Answer ${key}` });
const row = (key: string) => screen.getByRole("button", { name: new RegExp(`Title ${key}$`) });

describe("Inbox", () => {
  it("shows one at a time, and keeps what was written in the others", () => {
    render(<Inbox items={[item("a"), item("b")]} />);
    fireEvent.change(box("a") as HTMLElement, { target: { value: "half" } });
    fireEvent.click(row("b"));
    expect([box("a"), !!box("b")]).toEqual([null, true]);
    expect(row("b").getAttribute("aria-current")).toBe("true");
    fireEvent.click(row("a"));
    expect(box("a")?.value).toBe("half");
  });

  it("opens no other one by itself once it is answered, but offers the next that waits", () => {
    const { rerender } = render(<Inbox items={[item("a"), item("b", true), item("c")]} />);
    expect(screen.queryByRole("button", { name: /^Next/ })).toBeNull();
    rerender(<Inbox items={[item("a", true), item("b", true), item("c")]} />);
    expect(box("a")).toBeTruthy();
    expect(row("a").textContent).toContain("No longer waits");
    fireEvent.click(screen.getByRole("button", { name: "Next: Title c" }));
    expect(box("c")).toBeTruthy();
    expect(document.activeElement?.contains(box("c"))).toBe(true);
  });

  it("gives the focus back to its row when one is closed on a phone", () => {
    render(<Inbox items={[item("a"), item("b")]} />);
    fireEvent.click(row("b"));
    expect(document.activeElement?.contains(box("b"))).toBe(true);
    fireEvent.change(box("b") as HTMLElement, { target: { value: "half" } });
    fireEvent.click(screen.getByRole("button", { name: "‹ All 2" }));
    expect(document.activeElement).toBe(row("b"));
    fireEvent.click(row("b"));
    expect(box("b")?.value).toBe("half");
  });
});
