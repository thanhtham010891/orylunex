import { renderHook } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { useDocumentTitle, useTitleCount } from "./useDocumentTitle";

describe("useDocumentTitle", () => {
  it("names the page before the app, and only the app without a title", () => {
    const { rerender } = renderHook(({ title }) => useDocumentTitle(title), { initialProps: { title: "Trash" } });
    expect(document.title).toBe("Trash · Orylunex");
    rerender({ title: "" });
    expect(document.title).toBe("Orylunex");
  });

  it("starts with what waits, on every page, while anything does", () => {
    const { rerender, unmount } = renderHook(
      ({ title, count }) => {
        useDocumentTitle(title);
        useTitleCount(count);
      },
      { initialProps: { title: "Website", count: 2 } },
    );
    expect(document.title).toBe("(2) Website · Orylunex");
    rerender({ title: "", count: 2 });
    expect(document.title).toBe("(2) Orylunex");
    rerender({ title: "", count: 0 });
    expect(document.title).toBe("Orylunex");
    rerender({ title: "Trash", count: 1 });
    unmount();
    expect(document.title).toBe("Trash · Orylunex");
  });
});
