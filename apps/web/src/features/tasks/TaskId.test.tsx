import { fireEvent, screen } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { renderApp } from "../../shared/test/render";
import { TaskId } from "./TaskId";

describe("TaskId", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("copies the task's number", async () => {
    const writeText = vi.fn(() => Promise.resolve());
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText } });
    renderApp(<TaskId id={12} />);
    fireEvent.click(screen.getByRole("button", { name: "Copy #12" }));
    expect(await screen.findByText("Copied #12")).toBeTruthy();
    expect(writeText).toHaveBeenCalledWith("#12");
  });

  it("says so when the clipboard refuses", async () => {
    vi.stubGlobal("navigator", { ...navigator, clipboard: { writeText: () => Promise.reject(new Error("Denied")) } });
    renderApp(<TaskId id={12} />);
    fireEvent.click(screen.getByRole("button", { name: "Copy #12" }));
    expect(await screen.findByText("Could not copy #12: the browser refused.")).toBeTruthy();
  });
});

describe("TaskId without a clipboard", () => {
  afterEach(() => vi.unstubAllGlobals());

  it("says so over plain http, where browsers offer none", async () => {
    vi.stubGlobal("navigator", { ...navigator, clipboard: undefined });
    renderApp(<TaskId id={12} />);
    fireEvent.click(screen.getByRole("button", { name: "Copy #12" }));
    expect(await screen.findByText("Could not copy #12: the browser refused.")).toBeTruthy();
  });
});
