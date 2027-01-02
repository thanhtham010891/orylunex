import { ownFile, type Speech, speechFile, type SpokenLanguage } from "./api";
import type { Hints } from "./engine";
import { SpeechProblem } from "./problem";
import type { Find, Report, Write } from "./recognizer.worker";
import { samplesOf } from "./sound";
import fast from "./wasm/tinyasr-relaxed.wasm?url";
import plain from "./wasm/tinyasr.wasm?url";

interface Wanted {
  sound: Blob;
  /** With several, the one that is spoken is found. */
  languages: SpokenLanguage[];
  files: Speech;
  hints: Hints;
  signal: AbortSignal;
  /** Hears how much is done, from 0 to 1, and the text so far, once it writes; before, it loads what it needs. */
  tell: (share: number, soFar: string) => void;
}

interface Written {
  /** Empty when nobody speaks in the recording. */
  text: string;
  language?: SpokenLanguage;
}

/** The faster program where the browser can run it. */
async function program(signal: AbortSignal) {
  const bytes = await ownFile(fast, signal);
  return WebAssembly.validate(bytes) ? bytes : ownFile(plain, signal);
}

/** Gives the worker an order, and waits for its answer. */
function answerOf(worker: Worker, order: Find | Write, moved: Transferable[], { signal, tell }: Wanted) {
  return new Promise<Exclude<Report, { share: number; soFar: string } | { failed: true }>>((done, fail) => {
    const failed = () => fail(new SpeechProblem("This recording could not be turned into text in this browser."));
    signal.throwIfAborted();
    signal.addEventListener("abort", () => fail(signal.reason as Error), { once: true });
    worker.onerror = failed;
    worker.onmessage = ({ data }: MessageEvent<Report>) => {
      if ("share" in data) tell(data.share, data.soFar);
      else if ("failed" in data) failed();
      else done(data);
    };
    worker.postMessage(order, moved);
  });
}

/** The text of a recording. All of it happens in this browser. Another recognizer would change this file and those it
 * uses, not the page. */
export async function recognize(wanted: Wanted): Promise<Written> {
  const { sound, languages, files, hints, signal, tell } = wanted;
  const samples = await samplesOf(sound, signal);
  const [code, detector, finder] = await Promise.all([
    program(signal),
    speechFile(files.detector, signal),
    languages.length > 1 ? speechFile(files.finder, signal) : null,
  ]);
  const worker = new Worker(new URL("./recognizer.worker.ts", import.meta.url), { type: "module" });
  try {
    const find: Find = { program: code, detector, finder, samples, languages: languages.map((one) => one.code) };
    const moved = [code, detector, samples.buffer, ...(finder ? [finder] : [])];
    const found = await answerOf(worker, find, moved, wanted);
    const language = languages.find((one) => "language" in found && one.code === found.language);
    if (!language) return { text: "" };
    const model = await speechFile(language.model, signal);
    tell(0, "");
    const written = await answerOf(worker, { model, language: language.code, hints }, [model], wanted);
    return { text: "text" in written ? written.text : "", language };
  } finally {
    worker.terminate();
  }
}
