import { afterEach, beforeEach, expect, it, vi } from "vitest";
import { samplesOf } from "./sound";

/** A browser that reads `seconds` in the head of a file (an error without it), learns `end` by going there, and unpacks
 * the file into `channels`. */
function browser(seconds: number | undefined, channels?: number[][], duration = 1, end?: number) {
  const decode = vi.fn(() =>
    channels
      ? Promise.resolve({
          duration,
          length: channels[0]?.length,
          numberOfChannels: channels.length,
          getChannelData: (c: number) => new Float32Array(channels[c] ?? []),
        })
      : Promise.reject(new Error("unknown sound")),
  );
  vi.stubGlobal(
    "Audio",
    class {
      duration = seconds;
      onloadedmetadata?: () => void;
      ondurationchange?: () => void;
      onerror?: () => void;
      removeAttribute = () => undefined;
      set currentTime(_: number) {
        if (end === undefined) return;
        this.duration = end;
        queueMicrotask(() => this.ondurationchange?.());
      }
      set src(_: string) {
        queueMicrotask(() => (seconds === undefined ? this.onerror?.() : this.onloadedmetadata?.()));
      }
    },
  );
  vi.stubGlobal(
    "OfflineAudioContext",
    class {
      decodeAudioData = decode;
      constructor(_channels: number, _length: number, rate: number) {
        asked = rate;
      }
    },
  );
  return decode;
}

let asked = 0;
const SOUND = new Blob(["sound"]);

const released = vi.fn();

beforeEach(() => {
  released.mockClear();
  vi.spyOn(URL, "createObjectURL").mockReturnValue("blob:x");
  vi.spyOn(URL, "revokeObjectURL").mockImplementation(released);
});
afterEach(() => {
  vi.useRealTimers();
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

it("makes one channel of all", async () => {
  browser(1, [
    [1, 0.5],
    [0, -0.5],
  ]);
  expect([...(await samplesOf(SOUND, new AbortController().signal))]).toEqual([0.5, 0]);
  expect(asked).toBe(16_000); // what the recognizer hears
  expect(released).toHaveBeenCalledWith("blob:x");
});

it("refuses a long recording before it unpacks it", async () => {
  const decode = browser(30 * 60 + 1, [[0]]);
  await expect(samplesOf(SOUND, new AbortController().signal)).rejects.toThrow("longer than 30 minutes");
  expect(decode).not.toHaveBeenCalled();
});

it("looks for the end of a recording that does not say its length", async () => {
  const decode = browser(Infinity, [[0]], 1, 30 * 60 + 1);
  await expect(samplesOf(SOUND, new AbortController().signal)).rejects.toThrow("longer than 30 minutes");
  expect(decode).not.toHaveBeenCalled();
});

it("refuses a large recording whose length stays unknown, and unpacks a small one to see", async () => {
  vi.useFakeTimers({ shouldAdvanceTime: true, advanceTimeDelta: 1000 });
  const decode = browser(Infinity, [[0]], 30 * 60 + 1);
  const large = { size: 40_000_000, arrayBuffer: () => Promise.resolve(new ArrayBuffer(1)) } as Blob;
  await expect(samplesOf(large, new AbortController().signal)).rejects.toThrow("longer than 30 minutes");
  expect(decode).not.toHaveBeenCalled();
  await expect(samplesOf(SOUND, new AbortController().signal)).rejects.toThrow("longer than 30 minutes");
});

it("says when the browser cannot read the recording", async () => {
  browser(undefined);
  await expect(samplesOf(SOUND, new AbortController().signal)).rejects.toThrow("cannot read this recording");
});

it("does not unpack a recording that is no longer wanted", async () => {
  const decode = browser(1, [[0]]);
  await expect(samplesOf(SOUND, AbortSignal.abort())).rejects.toThrow();
  expect(decode).not.toHaveBeenCalled();
});
