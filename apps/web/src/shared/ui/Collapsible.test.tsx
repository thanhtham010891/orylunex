import { fireEvent, render, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { Collapsible } from "./Collapsible";

/** jsdom has no layout: the text is as tall as `height`, the box shows 640px of it. */
function sized(height: number) {
  vi.spyOn(HTMLElement.prototype, "scrollHeight", "get").mockReturnValue(height);
  vi.spyOn(HTMLElement.prototype, "clientHeight", "get").mockReturnValue(Math.min(height, 640));
}

function show() {
  render(
    <Collapsible>
      <p>Start</p>
      <a href="https://example.com">Far below</a>
    </Collapsible>,
  );
  const box = screen.getByText("Start").parentElement?.parentElement;
  if (!box) throw new Error("no box");
  return box;
}

describe("Collapsible", () => {
  afterEach(() => vi.restoreAllMocks());

  it("shows a short text as it is", () => {
    sized(300);
    const box = show();
    expect(box.dataset.folded).toBeUndefined();
    expect(screen.queryByRole("button")).toBeNull();
  });

  it("folds a long text, and opens and folds it back", () => {
    sized(2000);
    const box = show();
    expect(box.dataset.folded).toBe("true");
    const button = screen.getByRole("button", { name: "Show all" });
    expect(button.getAttribute("aria-expanded")).toBe("false");
    expect(button.getAttribute("aria-controls")).toBe(box.id);

    fireEvent.click(button);
    expect(box.dataset.folded).toBeUndefined();
    expect(box.className).toBe("");
    expect(button.getAttribute("aria-expanded")).toBe("true");

    const scrolled = vi.fn();
    box.scrollIntoView = scrolled;
    fireEvent.click(screen.getByRole("button", { name: "Show less" }));
    expect(box.dataset.folded).toBe("true");
    expect(scrolled).toHaveBeenCalledOnce();
  });

  it("says about how much is hidden, when asked to", () => {
    sized(2000);
    render(
      <Collapsible counted>
        <p>Start</p>
      </Collapsible>,
    );
    expect(screen.getByRole("button", { name: "Show all, about 68 more lines" })).toBeTruthy();
  });

  it("opens when the focus moves to something out of sight", () => {
    sized(2000);
    const box = show();
    const link = screen.getByRole("link", { name: "Far below" });
    vi.spyOn(box, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 0, 600, 640));
    vi.spyOn(link, "getBoundingClientRect").mockReturnValue(new DOMRect(0, 1500, 80, 20));
    fireEvent.focus(link);
    expect(box.dataset.folded).toBeUndefined();
  });
});
