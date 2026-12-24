import { screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { fakeApi, renderApp } from "../../shared/test/render";
import { SessionBoundary } from "./SessionBoundary";
import { makeSession } from "./testing";

const overlay = vi.hoisted(() => ({ loads: 0 }));
vi.mock("./SignInOverlay", async (actual) => {
  overlay.loads += 1;
  return actual();
});

describe("SessionBoundary", () => {
  it("loads the sign-in overlay's code while signed in, before the session ends", async () => {
    fakeApi({ "GET /api/session": () => makeSession() });
    renderApp(
      <SessionBoundary>
        <p>The page</p>
      </SessionBoundary>,
    );
    expect(await screen.findByText("The page")).toBeTruthy();
    expect(screen.queryByRole("dialog")).toBeNull();
    await waitFor(() => expect(overlay.loads).toBe(1));
  });
});
