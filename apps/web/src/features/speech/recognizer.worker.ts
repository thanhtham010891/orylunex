/** Turns one recording into text, away from the page, which stays usable meanwhile. */
import { type Hints, languageOf, type Samples, textOf, type Tinyasr } from "./engine";

/** The first order: which of `languages` is spoken. `finder` is not needed for a single one. Files are the bytes of
 * theirs, all but `program` compressed with gzip. */
export interface Find {
  program: ArrayBuffer;
  detector: ArrayBuffer;
  finder: ArrayBuffer | null;
  samples: Samples;
  languages: string[];
}
/** The second: the text, once the model of that language is there. */
export interface Write {
  model: ArrayBuffer;
  language: string;
  hints: Hints;
}
/** `language` answers the first order, "" when nobody speaks; `text` the second. `soFar`: the text of the `share` that is
 * done. */
export type Report = { language: string } | { share: number; soFar: string } | { text: string } | { failed: true };

const unpacked = async (gzip: ArrayBuffer) =>
  new Uint8Array(
    await new Response(new Blob([gzip]).stream().pipeThrough(new DecompressionStream("gzip"))).arrayBuffer(),
  );
const report = (what: Report) => self.postMessage(what);

let ready: { asr: Tinyasr; detector: Uint8Array; samples: Samples } | undefined;

async function find({ program, finder, samples, languages, ...files }: Find) {
  const env = { now: () => performance.now() / 1000 };
  const [{ instance }, detector] = await Promise.all([
    WebAssembly.instantiate(program, { env }),
    unpacked(files.detector),
  ]);
  const asr = instance.exports as unknown as Tinyasr;
  ready = { asr, detector, samples };
  const spoken = { detector, samples, languages };
  report({ language: finder ? languageOf(asr, { ...spoken, finder: await unpacked(finder) }) : (languages[0] ?? "") });
}

async function write({ model, language, hints }: Write) {
  if (!ready) throw new Error("There is no recording yet");
  const { asr, detector, samples } = ready;
  const recording = { model: await unpacked(model), detector, samples, language, hints };
  report({ text: textOf(asr, recording, (share, soFar) => report({ share, soFar })) });
}

self.onmessage = ({ data }: MessageEvent<Find | Write>) => {
  ("program" in data ? find(data) : write(data)).catch((error: unknown) => {
    console.error(error);
    report({ failed: true });
  });
};
