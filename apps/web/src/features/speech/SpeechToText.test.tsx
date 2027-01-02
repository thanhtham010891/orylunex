import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { beforeEach, describe, expect, it, vi } from "vitest";
import { renderApp } from "../../shared/test/render";
import { SpeechProblem } from "./problem";
import { recognize } from "./recognizer";
import { SpeechToText } from "./SpeechToText";

vi.mock("./recognizer", () => ({ recognize: vi.fn() }));
const recognized = vi.mocked(recognize);

const FILE = {
  id: 7,
  task_id: 3,
  filename: "talk.m4a",
  content_type: "audio/mp4",
  size: 10,
  sha256: "",
  created_at: "2026-12-01T00:00:00Z",
  added_by: null,
};
const ENGLISH = { code: "en", name: "English", model: "en.gz", size: 32_201_841 };
const VIETNAMESE = { code: "vi", name: "Vietnamese", model: "vi.gz", size: 36_794_068 };

let saved: FormData | undefined;

function open(
  languages = [ENGLISH, VIETNAMESE],
  upload = () => Promise.resolve(Response.json({ ...FILE, id: 8, filename: "talk.txt" })),
) {
  vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
    if (init?.method === "POST") {
      saved = init.body as FormData;
      return upload();
    }
    if (url.endsWith("/content")) return Promise.resolve(new Response("sound"));
    return Promise.resolve(
      new Response(JSON.stringify(url === "/api/speech" ? { languages, detector: "d.gz", finder: "f.gz" } : [])),
    );
  });
  return renderApp(<SpeechToText recording={FILE} names="Website" />);
}

async function start() {
  const button = await screen.findByRole<HTMLButtonElement>("button", { name: "Turn into text" });
  await waitFor(() => expect(button.disabled).toBe(false));
  fireEvent.click(button);
}

beforeEach(() => {
  localStorage.clear();
  saved = undefined;
  recognized.mockReset();
});

describe("SpeechToText", () => {
  it("shows the text to correct, then saves it as a text file of the task", async () => {
    recognized.mockResolvedValue({ text: "Chao anh", language: VIETNAMESE });
    open();
    await start();
    const box = await screen.findByLabelText<HTMLTextAreaElement>("Text of the recording");
    expect(box.value).toBe("Chao anh");
    expect(recognized.mock.calls[0]?.[0]).toMatchObject({ languages: [ENGLISH, VIETNAMESE] });
    expect(screen.getByText(/Heard as Vietnamese/)).toBeTruthy();
    expect(document.activeElement).toBe(box);
    expect(recognized.mock.calls[0]?.[0].hints.names).toBe("Website");
    fireEvent.change(box, { target: { value: "Chào anh" } });
    fireEvent.click(screen.getByRole("button", { name: "Save as text file" }));
    const link = await screen.findByRole("link", { name: "talk.txt" });
    expect(link.getAttribute("href")).toBe("/tasks/3/files/8");
    const file = saved?.get("file") as File;
    expect(file.name).toBe("talk.txt");
    expect(await file.text()).toBe("Chào anh\n");
  });

  it("finds the language, unless one is chosen or there is only one", async () => {
    recognized.mockResolvedValue({ text: "Chao", language: VIETNAMESE });
    const { unmount } = open();
    const choice = await screen.findByLabelText<HTMLSelectElement>("Language spoken");
    expect(choice.selectedOptions[0]?.text).toBe("Detect language");
    fireEvent.change(choice, { target: { value: "vi" } });
    await start();
    await screen.findByLabelText("Text of the recording");
    expect(recognized.mock.calls[0]?.[0].languages).toEqual([VIETNAMESE]);
    expect(screen.queryByText(/Heard as/)).toBeNull();
    unmount();
    open([ENGLISH]);
    await screen.findByRole("button", { name: "Turn into text" });
    expect(screen.queryByLabelText("Language spoken")).toBeNull();
  });

  it("shows how much is done, and stops when told to", async () => {
    let tell: (share: number, soFar: string) => void = () => undefined;
    let signal: AbortSignal | undefined;
    recognized.mockImplementation((wanted) => {
      ({ tell, signal } = wanted);
      return new Promise((_, fail) => wanted.signal.addEventListener("abort", () => fail(new Error("stopped"))));
    });
    open();
    await start();
    expect(await screen.findByText(/^Getting ready.* 35/)).toBeTruthy();
    tell(0.42, "");
    await waitFor(() => expect(screen.getByRole("progressbar").getAttribute("aria-valuenow")).toBe("42"));
    fireEvent.click(screen.getByRole("button", { name: "Cancel" }));
    expect(signal?.aborted).toBe(true);
    expect(await screen.findByRole("button", { name: "Turn into text" })).toBeTruthy();
    act(() => tell(0.5, "Chao")); // too late
    expect(screen.queryByRole("progressbar")).toBeNull();
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("shows the text as it comes, and keeps it when stopped", async () => {
    let more: () => void = () => undefined;
    recognized.mockImplementation(({ tell, signal }) => {
      tell(0.4, "Chao");
      more = () => tell(0.42, "Chao anh");
      return new Promise((_, fail) => signal.addEventListener("abort", () => fail(new Error("stopped"))));
    });
    open();
    await start();
    const soFar = await screen.findByLabelText<HTMLTextAreaElement>("Text so far");
    soFar.setSelectionRange(1, 3);
    act(more);
    expect([soFar.value, soFar.selectionStart, soFar.selectionEnd]).toEqual(["Chao anh", 1, 3]);
    fireEvent.click(screen.getByRole("button", { name: "Stop" }));
    const box = await screen.findByLabelText<HTMLTextAreaElement>("Text of the recording");
    expect([box.value, document.activeElement]).toEqual(["Chao anh", box]);
    expect(screen.getByText(/Stopped at 42% of the recording/)).toBeTruthy();
  });

  it("keeps the text so far when it fails on the way", async () => {
    recognized.mockImplementation(({ tell }) => {
      tell(0.42, "Chao anh");
      return Promise.reject(new SpeechProblem("It broke."));
    });
    open();
    await start();
    expect((await screen.findByLabelText<HTMLTextAreaElement>("Text of the recording")).value).toBe("Chao anh");
    expect(screen.getByRole("alert").textContent).toContain("It broke.");
    fireEvent.click(screen.getByRole("button", { name: "Save as text file" }));
    await screen.findByRole("link", { name: "talk.txt" });
    expect(screen.queryByRole("alert")).toBeNull();
  });

  it("stops when the page is left", async () => {
    recognized.mockReturnValue(new Promise(() => undefined));
    const { unmount } = open();
    await start();
    await waitFor(() => expect(recognized).toHaveBeenCalled());
    unmount();
    expect(recognized.mock.calls[0]?.[0].signal.aborted).toBe(true);
  });

  it("keeps the text when it cannot be saved, or speech is turned off meanwhile", async () => {
    recognized.mockResolvedValue({ text: "Chao" });
    const languages = [ENGLISH];
    const { client } = open(languages, () => Promise.resolve(Response.json({ detail: "Full" }, { status: 422 })));
    await start();
    const box = await screen.findByLabelText<HTMLTextAreaElement>("Text of the recording");
    fireEvent.click(screen.getByRole("button", { name: "Save as text file" }));
    expect(box.readOnly).toBe(true); // a correction made now would not be in the file
    await waitFor(() => expect(box.readOnly).toBe(false));
    languages.length = 0;
    await act(() => client.invalidateQueries());
    expect(screen.getByLabelText<HTMLTextAreaElement>("Text of the recording").value).toBe("Chao");
    const leaves = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(leaves);
    expect(leaves.defaultPrevented).toBe(true);
  });

  it("says why there is no text", async () => {
    recognized.mockRejectedValueOnce(new SpeechProblem("Too long.")).mockResolvedValueOnce({ text: "" });
    open();
    await start();
    expect((await screen.findByRole("alert")).textContent).toContain("Too long.");
    await start();
    expect(await screen.findByText("No speech was found in this recording.")).toBeTruthy();
  });

  it("throws the text away when told to, and sure", async () => {
    recognized.mockResolvedValue({ text: "Chao" });
    open();
    await start();
    fireEvent.click(await screen.findByRole("button", { name: "Discard" }));
    expect(screen.getByLabelText("Text of the recording")).toBeTruthy();
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Discard" }));
    expect(screen.queryByLabelText("Text of the recording")).toBeNull();
    expect(saved).toBeUndefined();
  });
});
