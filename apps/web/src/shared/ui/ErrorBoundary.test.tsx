import { fireEvent, render, screen } from "@testing-library/react";
import { lazy, Suspense } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { ErrorBoundary, isStaleCode } from "./ErrorBoundary";

// React reports every caught render error on the console; the tests expect them.
beforeEach(() => vi.spyOn(console, "error").mockImplementation(() => undefined));
afterEach(() => vi.restoreAllMocks());

const gone = () => new TypeError("Failed to fetch dynamically imported module: http://localhost/assets/Page-abc.js");

describe("ErrorBoundary", () => {
  it("offers to reload when a page's code cannot be loaded", async () => {
    const Page = lazy(() => Promise.reject(gone()));
    render(
      <ErrorBoundary>
        <Suspense fallback="Loading">
          <Page />
        </Suspense>
      </ErrorBoundary>,
    );
    expect(await screen.findByRole("button", { name: "Reload to get the new version" })).toBeTruthy();
    expect(screen.queryByRole("button", { name: "Retry" })).toBeNull();
  });

  it("shows the error state with Retry for a render error, and Retry renders again", () => {
    let broken = true;
    function Part() {
      if (broken) throw new Error("render failed");
      return <p>Back again</p>;
    }
    render(
      <ErrorBoundary>
        <Part />
      </ErrorBoundary>,
    );
    expect(screen.getByText("Something went wrong")).toBeTruthy();
    broken = false;
    fireEvent.click(screen.getByRole("button", { name: "Retry" }));
    expect(screen.getByText("Back again")).toBeTruthy();
  });

  it("starts clean on another page", () => {
    function Part({ fail }: { fail: boolean }) {
      if (fail) throw new Error("render failed");
      return <p>Other page</p>;
    }
    const { rerender } = render(
      <ErrorBoundary resetKey="/a">
        <Part fail />
      </ErrorBoundary>,
    );
    expect(screen.getByText("Something went wrong")).toBeTruthy();
    rerender(
      <ErrorBoundary resetKey="/b">
        <Part fail={false} />
      </ErrorBoundary>,
    );
    expect(screen.getByText("Other page")).toBeTruthy();
  });
});

describe("isStaleCode", () => {
  it("knows how each browser says a module is gone", () => {
    expect(isStaleCode(gone())).toBe(true);
    expect(isStaleCode(new TypeError("error loading dynamically imported module: /assets/x.js"))).toBe(true);
    expect(isStaleCode(new TypeError("Importing a module script failed."))).toBe(true);
    expect(isStaleCode(new Error("Unable to preload CSS for /assets/x.css"))).toBe(true);
    expect(isStaleCode(new Error("render failed"))).toBe(false);
    expect(isStaleCode("Failed to fetch dynamically imported module")).toBe(false);
  });
});
