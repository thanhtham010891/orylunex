import { act, fireEvent, screen, waitFor, within } from "@testing-library/react";
import { useState } from "react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";
import { fakeApi, renderApp } from "../../shared/test/render";
import { SpeechProblem } from "./problem";
import { RecordComment } from "./RecordComment";
import { recognize } from "./recognizer";

vi.mock("./recognizer", () => ({ recognize: vi.fn() }));
const recognized = vi.mocked(recognize);

/** A recorder of the browser, and the microphone it has. */
class FakeRecorder {
  static made: FakeRecorder[] = [];
  static plays: string[] = [];
  static heard = "sound";
  static broken = false;
  static isTypeSupported = (type: string) => FakeRecorder.plays.includes(type);
  state = "inactive";
  mimeType: string;
  ondataavailable?: (event: { data: Blob }) => void;
  onstop?: () => void;
  constructor(_microphone: unknown, options: { mimeType: string }) {
    this.mimeType = options.mimeType;
    FakeRecorder.made.push(this);
  }
  start() {
    if (FakeRecorder.broken) throw new Error("odd");
    this.state = "recording";
  }
  stop() {
    this.state = "inactive";
    this.ondataavailable?.({ data: new Blob([FakeRecorder.heard]) });
    this.onstop?.();
  }
}
const closed = vi.fn();
const track: { stop: () => void; onmute?: () => void; onunmute?: () => void } = { stop: closed };
const microphone = { getTracks: () => [track] };
const ask = vi.fn();

const LANGUAGE = { code: "vi", name: "Vietnamese", model: "vi.gz", size: 36_794_068 };
let uploads: File[] = [];

/** A comment, as the recorder knows it. */
function Box() {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const write = (more: string) => Promise.resolve(setText((was) => was + more));
  return (
    <>
      <textarea aria-label="Comment" value={text} readOnly />
      <button disabled={busy}>Comment</button>
      <RecordComment taskId={3} names="Website" write={write} onBusy={setBusy} />
    </>
  );
}

function open({ languages = [LANGUAGE], full = false, files = 0 } = {}) {
  const refused = { full };
  const calls = fakeApi({
    "GET /api/speech": () => ({ body: { languages, detector: "d.gz", finder: "f.gz" } }),
    "GET /api/tasks/3/attachments": () => ({ body: Array.from({ length: files }, (_, id) => ({ id })) }),
    "POST /api/tasks/3/attachments": () =>
      refused.full
        ? { status: 413, body: { detail: "The disk is full" } }
        : { status: 201, body: { id: 34, task_id: 3, filename: "talk.m4a", content_type: "audio/mp4" } },
  });
  const real = window.fetch.bind(window);
  vi.stubGlobal("fetch", (url: string, init?: RequestInit) => {
    if (init?.body instanceof FormData) uploads.push(init.body.get("file") as File);
    return real(url, init);
  });
  const shown = renderApp(<Box />);
  return { ...shown, calls, refused };
}

const comment = () => screen.getByLabelText<HTMLTextAreaElement>("Comment");
const press = async (name: string) => fireEvent.click(await screen.findByRole("button", { name }));

beforeEach(() => {
  uploads = [];
  FakeRecorder.made = [];
  FakeRecorder.plays = ["audio/mp4;codecs=mp4a.40.2", "audio/webm;codecs=opus"];
  FakeRecorder.heard = "sound";
  FakeRecorder.broken = false;
  closed.mockReset();
  recognized.mockReset();
  ask.mockReset().mockResolvedValue(microphone);
  vi.stubGlobal("isSecureContext", true);
  vi.stubGlobal("MediaRecorder", FakeRecorder);
  Object.defineProperty(navigator, "mediaDevices", { value: { getUserMedia: ask }, configurable: true });
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  Reflect.deleteProperty(navigator, "mediaDevices");
});

describe("RecordComment", () => {
  it("attaches the recording, and writes it with its text, once", async () => {
    recognized.mockResolvedValue({ text: "Chào anh", language: LANGUAGE });
    open();
    await press("Record");
    await press("Stop");
    await waitFor(() => expect(comment().value).toBe("[talk.m4a](attachment:34)\n\nChào anh"));
    expect(uploads[0]?.name).toMatch(/^recording-\d{4}-\d\d-\d\d-\d{4}\.m4a$/);
    expect(closed).toHaveBeenCalled();
    expect(recognized.mock.calls[0]?.[0]).toMatchObject({ languages: [LANGUAGE], hints: { names: "Website" } });
    expect(await screen.findByRole("button", { name: "Record" })).toBeTruthy();
  });

  it("says that it is busy, shows the text as it comes, and keeps it when stopped", async () => {
    recognized.mockImplementation(({ tell, signal }) => {
      tell(0.4, "Chào");
      return new Promise((_, fail) => signal.addEventListener("abort", () => fail(new Error("stopped"))));
    });
    vi.useFakeTimers({ toFake: ["Date"] });
    open();
    await press("Record");
    expect(await screen.findByText("of 10:00")).toBeTruthy();
    expect(screen.getByRole<HTMLButtonElement>("button", { name: "Comment" }).disabled).toBe(true);
    await press("Stop");
    expect((await screen.findByLabelText<HTMLTextAreaElement>("Text so far")).value).toBe("Chào");
    await press("Stop"); // the second click of a double click
    await act(() => Promise.resolve());
    expect(screen.getByLabelText("Text so far")).toBeTruthy();
    expect(comment().value).toBe("");
    vi.advanceTimersByTime(1_000);
    await press("Stop");
    await waitFor(() => expect(comment().value).toContain("(attachment:34)\n\nChào"));
    expect(screen.queryByRole("alert")).toBeNull();
    const send = screen.getByRole<HTMLButtonElement>("button", { name: "Comment" });
    await waitFor(() => expect(send.disabled).toBe(false));
  });

  it("names the recording alone when there is no text, and says why", async () => {
    recognized.mockRejectedValueOnce(new SpeechProblem("It broke.")).mockResolvedValueOnce({ text: "" });
    open();
    await press("Record");
    await press("Stop");
    expect((await screen.findByRole("alert")).textContent).toBe("It broke.");
    expect(comment().value).toBe("[talk.m4a](attachment:34)");
    await press("Record");
    await press("Stop");
    expect(await screen.findByText("No speech was found in this recording.")).toBeTruthy();
  });

  it("keeps a recording that cannot be attached, to try again", async () => {
    recognized.mockResolvedValue({ text: "Chào" });
    const { refused } = open({ full: true });
    await press("Record");
    await press("Stop");
    expect(await screen.findByText("The recording is not saved.", { selector: "span" })).toBeTruthy();
    const leaves = new Event("beforeunload", { cancelable: true });
    window.dispatchEvent(leaves);
    expect(leaves.defaultPrevented).toBe(true);
    const clicked = vi.spyOn(HTMLAnchorElement.prototype, "click").mockImplementation(() => undefined);
    URL.createObjectURL = () => "blob:here";
    await press("Download");
    expect(clicked).toHaveBeenCalled();
    refused.full = false;
    await press("Try again");
    await waitFor(() => expect(comment().value).toContain("Chào"));
    expect(uploads).toHaveLength(2);
  });

  it("stops by itself after ten minutes", async () => {
    recognized.mockResolvedValue({ text: "Chào" });
    open();
    await screen.findByRole("button", { name: "Record" });
    vi.useFakeTimers({ toFake: ["Date", "setInterval", "clearInterval"] });
    await press("Record");
    await screen.findByText("of 10:00");
    act(() => void vi.advanceTimersByTime(65_000));
    expect(screen.getByText(/^1:05/)).toBeTruthy();
    act(() => void vi.advanceTimersByTime(600_000));
    await vi.waitFor(() => expect(comment().value).toContain("Chào"));
  });

  it("throws a recording away, and a longer one only when sure", async () => {
    open();
    await press("Record");
    await press("Discard");
    await screen.findByRole("button", { name: "Record" });
    vi.useFakeTimers({ toFake: ["Date"] });
    await press("Record");
    await screen.findByText("of 10:00");
    vi.advanceTimersByTime(20_000);
    await press("Discard");
    expect(screen.getByText("of 10:00")).toBeTruthy();
    fireEvent.click(within(screen.getByRole("dialog")).getByRole("button", { name: "Discard" }));
    expect(screen.queryByText("of 10:00")).toBeNull();
    expect([uploads.length, comment().value]).toEqual([0, ""]);
  });

  it("asks about the recording of now, not about the next one", async () => {
    recognized.mockResolvedValue({ text: "Chào" });
    open();
    vi.useFakeTimers({ toFake: ["Date"] });
    await press("Record");
    await screen.findByText("of 10:00");
    vi.advanceTimersByTime(20_000);
    await press("Discard");
    act(() => FakeRecorder.made[0]?.stop()); // it ends while the question is open
    await waitFor(() => expect(comment().value).toContain("Chào"));
    await press("Record");
    await screen.findByText("of 10:00");
    expect(screen.queryByRole("dialog")).toBeNull();
  });

  it("keeps what there is when the microphone falls silent, and says so", async () => {
    recognized.mockResolvedValue({ text: "Chào" });
    open();
    await screen.findByRole("button", { name: "Record" });
    await press("Record");
    await screen.findByText("of 10:00");
    vi.useFakeTimers({ toFake: ["setTimeout", "clearTimeout"] });
    track.onmute?.();
    vi.advanceTimersByTime(2_000);
    track.onunmute?.();
    vi.advanceTimersByTime(5_000);
    expect(FakeRecorder.made[0]?.state).toBe("recording");
    track.onmute?.();
    act(() => void vi.advanceTimersByTime(3_000));
    vi.useRealTimers();
    await waitFor(() => expect(comment().value).toContain("Chào"));
    expect(screen.getByRole("alert").textContent).toBe("The microphone stopped, so the recording ended.");
  });

  it("closes the microphone when the recording cannot start", async () => {
    FakeRecorder.broken = true;
    open();
    await press("Record");
    await screen.findByRole("alert");
    expect(closed).toHaveBeenCalled();
  });

  it("does not record for a task that takes no more files", async () => {
    open({ files: 20 });
    await screen.findByRole("button", { name: "Record" });
    await waitFor(async () => {
      await press("Record");
      expect(screen.getByRole("alert").textContent).toContain("at most 20 attachments");
    });
    expect(uploads).toHaveLength(0);
  });

  it("says why it cannot record", async () => {
    ask.mockRejectedValueOnce(new DOMException("", "NotAllowedError")).mockRejectedValueOnce(new Error("odd"));
    open();
    await press("Record");
    expect((await screen.findByRole("alert")).textContent).toContain("does not let Orylunex use the microphone");
    await press("Record");
    expect(await screen.findByText("The microphone cannot be used.")).toBeTruthy();
    vi.stubGlobal("MediaRecorder", undefined);
    await press("Record");
    expect(await screen.findByText("This browser cannot record.")).toBeTruthy();
    vi.stubGlobal("isSecureContext", false);
    await press("Record");
    expect(await screen.findByText(/only at an address with https/)).toBeTruthy();
    FakeRecorder.heard = "";
    vi.stubGlobal("isSecureContext", true);
    vi.stubGlobal("MediaRecorder", FakeRecorder);
    await press("Record");
    await press("Stop");
    expect(await screen.findByText("Nothing was recorded.")).toBeTruthy();
  });

  it("closes the microphone when it is cancelled before it opens, and when the page is left", async () => {
    let give: (stream: unknown) => void = () => undefined;
    ask.mockReturnValueOnce(new Promise((done) => (give = done)));
    const { unmount } = open();
    await press("Record");
    await press("Cancel");
    await act(() => Promise.resolve(give(microphone)));
    expect(closed).toHaveBeenCalledTimes(1);
    expect(FakeRecorder.made).toHaveLength(0);
    await press("Record");
    await screen.findByText("of 10:00");
    unmount();
    expect(closed.mock.calls.length).toBeGreaterThan(1);
    expect(uploads).toHaveLength(0);
  });

  it("shows nothing while speech is off", async () => {
    const { calls } = open({ languages: [] });
    await waitFor(() => expect(calls.some((c) => c.path === "/api/speech")).toBe(true));
    await act(() => Promise.resolve());
    expect(screen.queryByRole("button", { name: "Record" })).toBeNull();
  });
});
