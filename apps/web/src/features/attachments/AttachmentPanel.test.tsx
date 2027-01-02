import { fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it } from "vitest";
import { LIMITS } from "../../shared/api/limits";
import { fakeApi, renderApp } from "../../shared/test/render";
import { AttachmentPanel } from "./AttachmentPanel";
import type { Attachment } from "./types";

const attachment = (id: number): Attachment => ({
  id,
  task_id: 3,
  filename: `file${id}.txt`,
  content_type: "text/plain",
  size: 10,
  sha256: "0".repeat(64),
  created_at: "2026-12-01T00:00:00+00:00",
});

const files = (...names: string[]) => names.map((name) => new File(["x"], name, { type: "text/plain" }));

describe("AttachmentPanel", () => {
  it("adds files dropped during an upload to it, and never goes past the limit", async () => {
    const stored = Array.from({ length: LIMITS.attachmentsPerTask - 2 }, (_, i) => attachment(i + 1));
    const calls = fakeApi({
      "GET /api/tasks/3/attachments": () => ({ body: stored }),
      "POST /api/tasks/3/attachments": () => ({ body: attachment(100), status: 201 }),
    });
    renderApp(<AttachmentPanel taskId={3} />);
    const zone = await screen.findByTestId("dropzone");
    fireEvent.drop(zone, { dataTransfer: { files: files("a.txt", "b.txt") } });
    // Dropped while the first file is still being sent.
    fireEvent.drop(zone, { dataTransfer: { files: files("c.txt", "d.txt") } });

    expect(await screen.findByText(`A task can have at most ${LIMITS.attachmentsPerTask} attachments.`)).toBeTruthy();
    await waitFor(() => expect(screen.queryByText(/^Uploading/)).toBeNull());
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(2);
  });

  it("takes a larger file when it is sound, and says the limit of each", async () => {
    const calls = fakeApi({
      "GET /api/tasks/3/attachments": () => ({ body: [] }),
      "POST /api/tasks/3/attachments": () => ({ body: attachment(100), status: 201 }),
    });
    const sized = (name: string, size: number) => Object.defineProperty(new File(["x"], name), "size", { value: size });
    renderApp(<AttachmentPanel taskId={3} />);
    fireEvent.drop(await screen.findByTestId("dropzone"), {
      dataTransfer: {
        files: [
          sized("plan.pdf", LIMITS.attachmentSize + 1),
          sized("day.mp3", LIMITS.audioSize + 1),
          sized("talk.M4A", LIMITS.audioSize),
        ],
      },
    });
    expect(await screen.findByText('"plan.pdf" is larger than 10 MB.')).toBeTruthy();
    expect(await screen.findByText('"day.mp3" is larger than 50 MB.')).toBeTruthy();
    expect(await screen.findByText('Uploaded "talk.M4A"')).toBeTruthy();
    expect(calls.filter((c) => c.method === "POST")).toHaveLength(1);
  });
});
