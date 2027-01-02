import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { keepSignInKey } from "../../shared/api/signInKey";
import { fakeApi, renderApp } from "../../shared/test/render";
import { AttachmentPanel } from "./AttachmentPanel";
import type { Attachment } from "./types";

const attachment = (id: number, filename: string, content_type: string): Attachment => ({
  id,
  task_id: 3,
  filename,
  content_type,
  size: 10,
  sha256: "0".repeat(64),
  created_at: "2026-12-01T00:00:00+00:00",
  added_by: null,
});
const STORED = [attachment(1, "dot.png", "image/png"), attachment(2, "notes.txt", "text/plain")];

describe("the content of attachments", () => {
  beforeEach(() => keepSignInKey("k1"));
  afterEach(() => {
    keepSignInKey(null);
    vi.restoreAllMocks();
  });

  it("is read with the sign-in key: images to show them, other files when they are downloaded", async () => {
    const calls = fakeApi({
      "GET /api/tasks/3/attachments": () => STORED,
      "GET /api/tasks/3/attachments/1/content": () => "png",
      "GET /api/tasks/3/attachments/2/content": () => "text",
    });
    const revoke = vi.spyOn(URL, "revokeObjectURL");
    const saved: string[] = [];
    vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(function (this: HTMLAnchorElement) {
      saved.push(this.download);
    });
    const { container, unmount } = renderApp(<AttachmentPanel taskId={3} />);
    await waitFor(() => expect(container.querySelector("img")?.getAttribute("src")).toMatch(/^blob:/));
    const read = () => calls.filter((c) => c.path.endsWith("/content"));
    expect(read().map((c) => [c.path, c.headers["X-Orylunex-Key"]])).toEqual([
      ["/api/tasks/3/attachments/1/content", "k1"],
    ]);
    fireEvent.click(screen.getByRole("button", { name: 'Download "notes.txt"' }));
    await waitFor(() => expect(saved).toEqual(["notes.txt"]));
    expect(read()).toHaveLength(2);
    expect(revoke).not.toHaveBeenCalled();
    unmount();
    expect(revoke).toHaveBeenCalledTimes(1); // the image's bytes are let go with the page
  });

  it("reads an image again when everything is refreshed, as after signing in again", async () => {
    const answers = [{ status: 401, body: { detail: "Sign in to go on", code: "signed_out" } }, "png"];
    fakeApi({
      "GET /api/tasks/3/attachments": () => STORED,
      "GET /api/tasks/3/attachments/1/content": () => answers.shift(),
    });
    const { container, client } = renderApp(<AttachmentPanel taskId={3} />);
    await waitFor(() => expect(answers).toHaveLength(1)); // refused once: the session had ended
    expect(container.querySelector("img")).toBeNull();
    await act(() => client.invalidateQueries());
    await waitFor(() => expect(container.querySelector("img")?.getAttribute("src")).toMatch(/^blob:/));
  });

  it("says why a file could not be downloaded, and shows an icon for an image that cannot be read", async () => {
    fakeApi({ "GET /api/tasks/3/attachments": () => STORED });
    const { container } = renderApp(<AttachmentPanel taskId={3} />);
    fireEvent.click(await screen.findByRole("button", { name: 'Download "dot.png"' }));
    expect(await screen.findByText("This item no longer exists, or it is in the trash.")).toBeTruthy();
    expect(container.querySelector("img")).toBeNull();
  });
});
