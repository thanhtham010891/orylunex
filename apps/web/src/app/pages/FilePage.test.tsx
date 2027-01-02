import { act, fireEvent, screen, waitFor } from "@testing-library/react";
import { describe, expect, it, vi } from "vitest";
import { makeTask } from "../../features/tasks/testing";
import { fakeApi, renderApp } from "../../shared/test/render";
import { FilePage } from "./FilePage";

/** Opens file 7 of task 3, whose bytes are `text`. */
function open(filename: string, content_type: string, text = "", id = 7, languages: object[] = []) {
  const file = { id: 7, task_id: 3, filename, content_type, size: 10, sha256: "", created_at: "2026-12-01T00:00:00Z" };
  vi.stubGlobal("fetch", (url: string) =>
    Promise.resolve(
      url.endsWith("/content")
        ? new Response(text)
        : new Response(
            JSON.stringify(
              url.endsWith("/attachments")
                ? [file]
                : url.startsWith("/api/projects")
                  ? []
                  : url === "/api/speech"
                    ? { languages, detector: "voice.gz", finder: "finder.gz" }
                    : makeTask({ id: 3, title: "Ship it" }),
            ),
          ),
    ),
  );
  return renderApp(<FilePage />, { route: `/tasks/3/files/${id}`, path: "/tasks/:taskId/files/:fileId" });
}

describe("FilePage", () => {
  it("shows markdown formatted, then as it was written, and leads back to the task", async () => {
    open("plan.md", "text/markdown", "# Goal\n\n**now**");
    expect(await screen.findByRole("heading", { name: "Goal" })).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "View source" }));
    expect(screen.getByText(/# Goal/)).toBeTruthy();
    fireEvent.click(screen.getByRole("button", { name: "View formatted" }));
    expect(screen.getByRole("heading", { name: "Goal" })).toBeTruthy();
    const back = await screen.findByRole("link", { name: "#3 Ship it" });
    expect(back.getAttribute("href")).toBe("/tasks/3#attachments");
  });

  it("shows CSV as a table, and says when it is cut", async () => {
    open("r.csv", "text/csv", `name,n\n${"x,1\n".repeat(1200)}`);
    expect(await screen.findByRole("columnheader", { name: "name" })).toBeTruthy();
    expect(document.querySelectorAll("tr")).toHaveLength(1000);
    expect(screen.getByRole("note").textContent).toContain("first 1000 rows");
  });

  it("shows JSON indented, and only the start of a long file", async () => {
    open("r.json", "application/json", '{"a":1}');
    expect((await screen.findByText(/"a": 1/)).textContent).toBe('{\n  "a": 1\n}');
    expect(screen.queryByRole("note")).toBeNull();
  });

  it("shows only the start of a long file, and says so", async () => {
    open("log.txt", "text/plain", "line\n".repeat(50_000));
    expect((await screen.findByRole("note")).textContent).toContain("Only the start");
    expect(screen.queryByRole("button", { name: "View source" })).toBeNull();
  });

  it("plays a recording, and offers the download when the browser cannot", async () => {
    const { client } = open("talk.mp3", "audio/mpeg", "sound");
    expect((await screen.findByText("Loading 10 B…")).role).toBe("status");
    const player = await screen.findByLabelText<HTMLAudioElement>("talk.mp3");
    const { src } = player;
    expect(src).toMatch(/^blob:/);
    await act(() => client.invalidateQueries()); // as after signing in again: the sound goes on
    expect(player.src).toBe(src);
    const known = vi.spyOn(player, "readyState", "get").mockReturnValue(4);
    fireEvent.error(player); // in the middle
    expect(screen.getByLabelText("talk.mp3")).toBe(player);
    known.mockRestore();
    expect(screen.getByText(/· MP3 ·/)).toBeTruthy();
    fireEvent.error(player);
    expect(screen.getByText(/cannot play this file/)).toBeTruthy();
    expect(screen.queryByLabelText("talk.mp3")).toBeNull();
    expect(screen.getByRole("button", { name: "Download" })).toBeTruthy();
  });

  it("offers the text of a recording only where speech is on, and of sound only", async () => {
    const button = () => screen.queryByRole("button", { name: "Turn into text" });
    const language = { code: "en", name: "English", model: "en.gz", size: 1 };
    const off = open("talk.mp3", "audio/mpeg", "sound", 7, []);
    await screen.findByLabelText("talk.mp3");
    expect(button()).toBeNull();
    off.unmount();
    const on = open("talk.mp3", "audio/mpeg", "sound", 7, [language]);
    await waitFor(() => expect(button()).toBeTruthy());
    on.unmount();
    open("log.txt", "text/plain", "line", 7, [language]);
    await screen.findByText("line");
    expect(button()).toBeNull();
  });

  it("keeps a recording that is deleted while it is open", async () => {
    const { client } = open("talk.mp3", "audio/mpeg", "sound");
    await screen.findByLabelText("talk.mp3");
    vi.stubGlobal("fetch", () => Promise.resolve(Response.json([])));
    await act(() =>
      client.invalidateQueries({ predicate: ({ queryKey }) => JSON.stringify(queryKey).includes("attach") }),
    );
    expect(screen.getByLabelText("talk.mp3")).toBeTruthy();
    expect(screen.queryByText("File not found")).toBeNull();
  });

  it("offers a PDF for download only, and says when there is no such file", async () => {
    const { unmount } = open("a.pdf", "application/pdf");
    expect(await screen.findByText("No preview for this type of file")).toBeTruthy();
    expect(screen.getAllByRole("button", { name: "Download" })).toHaveLength(1);
    unmount();
    open("a.txt", "text/plain", "", 8);
    expect(await screen.findByText("File not found")).toBeTruthy();
  });

  it("shows as written a markdown text that breaks its view", async () => {
    vi.spyOn(console, "error").mockImplementation(() => undefined);
    open("deep.md", "text/markdown", ">".repeat(10_000));
    expect((await screen.findByText(/^>+$/)).tagName).toBe("PRE");
    expect(screen.getByRole("button", { name: "Download" })).toBeTruthy();
    vi.restoreAllMocks();
  });

  it("leads back to the page of a wiki that a file is of", async () => {
    fakeApi({
      "GET /api/tasks/3": () => ({ status: 404, body: { detail: "Task 3 not found", code: "is_page" } }),
      "GET /api/mentions/pages": () => [{ id: 3, title: "Prices", project_id: 9, in_trash: false }],
      "GET /api/projects": () => [],
      "GET /api/tasks/3/attachments": () => [
        { id: 7, task_id: 3, filename: "a.txt", content_type: "text/plain", size: 1, sha256: "", created_at: "" },
      ],
      "GET /api/tasks/3/attachments/7/content": () => "x",
    });
    renderApp(<FilePage />, { route: "/tasks/3/files/7", path: "/tasks/:taskId/files/:fileId" });
    const back = await screen.findByRole("link", { name: "#3 Prices" });
    expect(back.getAttribute("href")).toBe("/projects/9/wiki/3#attachments");
  });
});
