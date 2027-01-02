import { Blob } from "node:buffer";
import { gzipSync } from "node:zlib";
import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { languageOf, textOf } from "./engine";
import type { Find, Write } from "./recognizer.worker";

vi.mock("./engine", () => ({ languageOf: vi.fn(() => "vi"), textOf: vi.fn() }));

const reports = vi.fn();

const gzip = (text: string) => new Uint8Array(gzipSync(text)).buffer;
const textIn = (bytes?: Uint8Array) => new TextDecoder().decode(bytes);

/** Gives the worker an order, and waits for its answer. */
async function order(data: Find | Write) {
  reports.mockClear();
  self.onmessage?.(new MessageEvent("message", { data }));
  await vi.waitUntil(() => reports.mock.calls.length > 0);
}

const find = (finder: ArrayBuffer | null): Find => ({
  program: new ArrayBuffer(0),
  detector: gzip("the detector"),
  finder,
  samples: new Float32Array(2),
  languages: ["en", "vi"],
});

beforeEach(async () => {
  vi.resetModules();
  vi.stubGlobal("postMessage", reports);
  vi.stubGlobal("Blob", Blob); // the one of jsdom has no streams
  vi.spyOn(WebAssembly, "instantiate").mockResolvedValue({ instance: { exports: {} } } as never);
  vi.mocked(languageOf).mockClear();
  await import("./recognizer.worker");
});
afterEach(() => {
  self.onmessage = null;
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("unpacks the files, finds the language, then writes the text", async () => {
  await order(find(gzip("the finder")));
  expect(reports).toHaveBeenCalledWith({ language: "vi" });
  const spoken = vi.mocked(languageOf).mock.calls[0]?.[1];
  expect([textIn(spoken?.finder), textIn(spoken?.detector)]).toEqual(["the finder", "the detector"]);

  vi.mocked(textOf).mockImplementation((_asr, _recording, tell) => {
    tell(0.5, "Chào");
    return "Chào anh";
  });
  await order({ model: gzip("the model"), language: "vi", hints: { names: "", terms: "" } });
  expect(reports.mock.calls).toEqual([[{ share: 0.5, soFar: "Chào" }], [{ text: "Chào anh" }]]);
  const recording = vi.mocked(textOf).mock.calls[0]?.[1];
  expect([textIn(recording?.model), textIn(recording?.detector)]).toEqual(["the model", "the detector"]);
});

it("takes the language it is given when there is nothing to find it with", async () => {
  await order(find(null));
  expect(reports).toHaveBeenCalledWith({ language: "en" });
  expect(languageOf).not.toHaveBeenCalled();
});

it("says so when it fails", async () => {
  const logged = vi.spyOn(console, "error").mockImplementation(() => undefined);
  await order({ model: new ArrayBuffer(0), language: "vi", hints: { names: "", terms: "" } });
  expect(reports).toHaveBeenCalledWith({ failed: true });
  expect(logged).toHaveBeenCalled();
});
