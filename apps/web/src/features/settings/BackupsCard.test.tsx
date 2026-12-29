import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { fakeApi, renderApp } from "../../shared/test/render";
import { BackupsCard } from "./BackupsCard";
import type { Backups } from "./backupsApi";

const GOOD: Backups = { kept: 7, folder: "/data/backups", latest: "2026-12-29", missing_files: 0, problem: null };

function show(fields: Partial<Backups> = {}) {
  fakeApi({ "GET /api/backups": () => ({ body: { ...GOOD, ...fields } }) });
  renderApp(<BackupsCard />);
}

const card = () => screen.getByRole("region", { name: "Daily backups" }).textContent;

describe("BackupsCard", () => {
  it("says when the newest is from and where they are", async () => {
    show();
    await waitFor(() => expect(card()).toContain("The newest is of Dec 29, 2026. Up to 7 are kept in /data/backups."));
    expect(screen.queryByRole("alert")).toBeNull();
    expect(card()).not.toContain("attached");
  });

  it("says why today has none, and still which one is the newest", async () => {
    show({ latest: "2026-12-28", problem: "The folder /Volumes/Disk is not there. Is its disk connected?" });
    expect((await screen.findByRole("alert")).textContent).toContain("Is its disk connected?");
    expect(card()).toContain("The newest is of Dec 28, 2026.");
  });

  it("does not say that the first one is being made when it failed", async () => {
    show({ latest: null, problem: "No space" });
    await screen.findByRole("alert");
    expect(card()).not.toContain("being made");
  });

  it("names the files that are not in it", async () => {
    show({ missing_files: 2, kept: 1 });
    await waitFor(() => expect(card()).toContain("2 attached files are not in it"));
    expect(card()).toContain("One is kept");
  });

  it("says that they are off", async () => {
    show({ kept: 0, latest: null });
    await waitFor(() => expect(card()).toContain("Off: backups_kept is 0"));
  });

  it("waits for the first one", async () => {
    vi.useFakeTimers({ shouldAdvanceTime: true });
    let latest: string | null = null;
    fakeApi({ "GET /api/backups": () => ({ body: { ...GOOD, latest } }) });
    renderApp(<BackupsCard />);
    await waitFor(() => expect(card()).toContain("The first one is being made."));
    latest = "2026-12-29";
    await vi.advanceTimersByTimeAsync(3100);
    await waitFor(() => expect(card()).toContain("The newest is of"));
    vi.useRealTimers();
  });

  it("can be asked again when it could not be read", async () => {
    let status = 500;
    fakeApi({ "GET /api/backups": () => (status === 500 ? { status, body: { detail: "x" } } : { body: GOOD }) });
    renderApp(<BackupsCard />);
    const retry = await screen.findByRole("button", { name: "Retry" });
    status = 200;
    fireEvent.click(retry);
    await waitFor(() => expect(card()).toContain("The newest is of"));
  });
});
