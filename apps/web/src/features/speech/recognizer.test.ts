import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { recognize } from "./recognizer";
import type { Report } from "./recognizer.worker";

vi.mock("./sound", () => ({ samplesOf: () => Promise.resolve(new Float32Array(2)) }));

class FakeWorker {
  static made: FakeWorker[] = [];
  onmessage?: (event: { data: Report }) => void;
  onerror?: () => void;
  postMessage = vi.fn();
  terminate = vi.fn();
  constructor() {
    FakeWorker.made.push(this);
  }
}

const loaded: string[] = [];
let fastRuns = true;

beforeEach(() => {
  FakeWorker.made = [];
  loaded.length = 0;
  fastRuns = true;
  vi.stubGlobal("Worker", FakeWorker);
  vi.stubGlobal("fetch", (url: string) => {
    loaded.push(url);
    return Promise.resolve(new Response("bytes"));
  });
  vi.spyOn(WebAssembly, "validate").mockImplementation(() => fastRuns);
});
afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

const VIETNAMESE = { code: "vi", name: "Vietnamese", model: "vi.gz", size: 1 };
const ENGLISH = { code: "en", name: "English", model: "en.gz", size: 1 };

/** Starts on a recording, up to where the worker has its first order. */
async function started(languages = [VIETNAMESE]) {
  const stop = new AbortController();
  const tell = vi.fn();
  const text = recognize({
    sound: new Blob(["sound"]),
    languages,
    files: { languages: [ENGLISH, VIETNAMESE], detector: "voice.gz", finder: "finder.gz" },
    hints: { names: "", terms: "" },
    signal: stop.signal,
    tell,
  });
  text.catch(() => undefined);
  const worker = await vi.waitUntil(() => FakeWorker.made[0]);
  return { text, tell, stop, worker };
}

/** Answers the first order, up to where the worker has the second. */
async function heard(worker: FakeWorker, language: string) {
  worker.onmessage?.({ data: { language } });
  await vi.waitUntil(() => worker.postMessage.mock.calls.length === 2);
}

it("finds the language, then loads only its model, tells how much is done, and gives the text", async () => {
  const { text, tell, worker } = await started([ENGLISH, VIETNAMESE]);
  expect(worker.postMessage.mock.calls[0]?.[0]).toMatchObject({ languages: ["en", "vi"] });
  expect(loaded).toContain("/api/speech/files/finder.gz");
  await heard(worker, "vi");
  expect(worker.postMessage.mock.calls[1]?.[0]).toMatchObject({ language: "vi" });
  worker.onmessage?.({ data: { share: 0.5, soFar: "Chào" } });
  worker.onmessage?.({ data: { text: "Chào anh" } });
  expect(await text).toEqual({ text: "Chào anh", language: VIETNAMESE });
  expect(tell.mock.calls).toEqual([
    [0, ""],
    [0.5, "Chào"],
  ]);
  expect(worker.terminate).toHaveBeenCalled();
  expect(loaded).toContain("/api/speech/files/vi.gz");
  expect(loaded).not.toContain("/api/speech/files/en.gz");
  expect(loaded.filter((url) => url.includes("wasm"))).toHaveLength(1);
});

it("does not look for the language when there is one to choose from", async () => {
  const { stop, worker } = await started();
  expect(worker.postMessage.mock.calls[0]?.[0]).toMatchObject({ finder: null, languages: ["vi"] });
  expect(loaded).not.toContain("/api/speech/files/finder.gz");
  stop.abort();
});

it("gives no text when nobody speaks", async () => {
  const { text, worker } = await started([ENGLISH, VIETNAMESE]);
  worker.onmessage?.({ data: { language: "" } });
  expect(await text).toEqual({ text: "" });
  expect(loaded).not.toContain("/api/speech/files/en.gz");
});

it("asks to reload the page when its files are gone, as after an upgrade", async () => {
  vi.stubGlobal("fetch", () => Promise.resolve(new Response("{}", { status: 404 })));
  const wanted = {
    sound: new Blob(),
    languages: [ENGLISH],
    files: { languages: [ENGLISH], detector: "voice.gz", finder: "finder.gz" },
    hints: { names: "", terms: "" },
    signal: new AbortController().signal,
    tell: vi.fn(),
  };
  await expect(recognize(wanted)).rejects.toThrow("Reload the page");
});

it("takes the plain program where the browser cannot run the faster one", async () => {
  fastRuns = false;
  const { stop } = await started();
  expect(loaded.filter((url) => url.includes("wasm"))).toHaveLength(2);
  stop.abort();
});

it("says so when the recognizer fails or does not start", async () => {
  const first = await started();
  first.worker.onmessage?.({ data: { failed: true } });
  await expect(first.text).rejects.toThrow("could not be turned into text");
  FakeWorker.made = [];
  const second = await started();
  second.worker.onerror?.();
  await expect(second.text).rejects.toThrow("could not be turned into text");
  expect(second.worker.terminate).toHaveBeenCalled();
});

it("ends the worker when it is stopped", async () => {
  const { text, stop, worker } = await started();
  stop.abort();
  await expect(text).rejects.toThrow();
  expect(worker.terminate).toHaveBeenCalled();
});
