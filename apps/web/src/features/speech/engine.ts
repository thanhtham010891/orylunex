/** What of tinyasr is used here. Its numbers are addresses in its own memory. */
export interface Tinyasr {
  memory: WebAssembly.Memory;
  tinyasr_alloc: (bytes: number) => number;
  tinyasr_dealloc: (at: number, bytes: number) => void;
  tinyasr_load: (model: number, size: number, detector: number, dSize: number, error: number, eSize: number) => number;
  tinyasr_file_new: (models: number, language: number, beam: number, error: number, eSize: number) => number;
  tinyasr_file_set_context: (file: number, title: number, about: number, caption: number, score: number) => void;
  tinyasr_file_push: (file: number, samples: number, count: number) => void;
  tinyasr_file_finish: (file: number) => void;
  tinyasr_file_next: (file: number) => number;
  tinyasr_file_position: (file: number) => number;
  tinylid_load: (model: number, size: number) => number;
  tinylid_set_vad: (finder: number, detector: number, size: number) => number;
  tinylid_detect: (
    finder: number,
    samples: number,
    count: number,
    languages: number,
    found: number,
    foundSize: number,
    sureness: number,
  ) => number;
  tinylid_free: (finder: number) => void;
}

/** Of one channel, 16,000 a second, from -1 to 1. */
export type Samples = Float32Array;

export interface Recording {
  model: Uint8Array;
  detector: Uint8Array;
  samples: Samples;
  language: string;
  hints: Hints;
}

/** Words that are likely in a recording: names, which matter most, and terms. */
export interface Hints {
  names: string;
  terms: string;
}

interface Word {
  text: string;
  start: number;
  end: number;
  /** No space before it. */
  join?: boolean;
}

export const SAMPLES_A_SECOND = 16_000;
const PUSHED = 5 * SAMPLES_A_SECOND;
/** How many ways to write the sound are compared. With 1, the fastest, the hints are not used. */
const BEAM = 4;
const MINUTE = 60 * SAMPLES_A_SECOND;
const ERROR_SIZE = 256;
const CODE_SIZE = 32;
/** Seconds of silence after which the text goes on in a new line. */
const LINE_AFTER = 1.5;

/** Reads and writes the memory of the recognizer. What is put there and not freed goes with its worker. */
function memoryOf(asr: Tinyasr) {
  const put = (bytes: Uint8Array) => {
    const at = asr.tinyasr_alloc(bytes.length);
    new Uint8Array(asr.memory.buffer).set(bytes, at);
    return at;
  };
  return {
    put,
    putText: (text: string) => put(new TextEncoder().encode(`${text.replaceAll("\0", "")}\0`)),
    read: (at: number) => {
      const bytes = new Uint8Array(asr.memory.buffer);
      return new TextDecoder().decode(bytes.slice(at, bytes.indexOf(0, at)));
    },
  };
}

interface Spoken {
  finder: Uint8Array;
  detector: Uint8Array;
  samples: Samples;
  /** The codes of those to choose from. */
  languages: string[];
}

/** Which of `languages` is spoken, from the first minute with speech in it; "" when nobody speaks. */
export function languageOf(asr: Tinyasr, { finder, detector, samples, languages }: Spoken): string {
  const { put, putText, read } = memoryOf(asr);
  const [finderAt, detectorAt] = [put(finder), put(detector)];
  const loaded = asr.tinylid_load(finderAt, finder.length);
  if (!loaded || asr.tinylid_set_vad(loaded, detectorAt, detector.length))
    throw new Error("The model that finds the language cannot be read");
  asr.tinyasr_dealloc(finderAt, finder.length); // it made its own copies
  asr.tinyasr_dealloc(detectorAt, detector.length);

  const [codes, found, part] = [
    putText(languages.join()),
    put(new Uint8Array(CODE_SIZE)),
    asr.tinyasr_alloc(MINUTE * 4),
  ];
  let code = "";
  for (let from = 0; from < samples.length && !code; from += MINUTE) {
    const minute = samples.subarray(from, from + MINUTE);
    new Float32Array(asr.memory.buffer, part, MINUTE).set(minute);
    if (asr.tinylid_detect(loaded, part, minute.length, codes, found, CODE_SIZE, 0) === 1) code = read(found);
  }
  asr.tinyasr_dealloc(part, MINUTE * 4);
  asr.tinylid_free(loaded);
  return code;
}

/** The text of a recording. `tell` hears how much of it is done, from 0 to 1, and its text so far, which only grows. */
export function textOf(
  asr: Tinyasr,
  { model, detector, samples, language, hints }: Recording,
  tell: (share: number, text: string) => void,
) {
  const { put, putText, read } = memoryOf(asr);
  const error = put(new Uint8Array(ERROR_SIZE));

  const [modelAt, detectorAt] = [put(model), put(detector)];
  const models = asr.tinyasr_load(modelAt, model.length, detectorAt, detector.length, error, ERROR_SIZE);
  if (!models) throw new Error(read(error));
  asr.tinyasr_dealloc(modelAt, model.length); // it made its own copies
  asr.tinyasr_dealloc(detectorAt, detector.length);

  const file = asr.tinyasr_file_new(models, putText(language), BEAM, error, ERROR_SIZE);
  if (!file) throw new Error(read(error));
  asr.tinyasr_file_set_context(file, putText(hints.names), 0, putText(hints.terms), 0);

  const words: Word[] = [];
  const drain = () => {
    for (let at = asr.tinyasr_file_next(file); at; at = asr.tinyasr_file_next(file)) {
      words.push(...(JSON.parse(read(at)) as Word[]));
    }
    tell(Math.min(1, (asr.tinyasr_file_position(file) * SAMPLES_A_SECOND) / samples.length), written(words));
  };
  const part = asr.tinyasr_alloc(PUSHED * 4);
  for (let from = 0; from < samples.length; from += PUSHED) {
    const pushed = samples.subarray(from, from + PUSHED);
    new Float32Array(asr.memory.buffer, part, PUSHED).set(pushed);
    asr.tinyasr_file_push(file, part, pushed.length);
    drain();
  }
  asr.tinyasr_file_finish(file);
  drain();
  return written(words);
}

/** The words as a text, in a new line after each long silence. */
export function written(words: Word[]): string {
  return words
    .map((word, i) => {
      const before = words[i - 1];
      if (!before) return word.text;
      if (word.start - before.end >= LINE_AFTER) return `\n${word.text}`;
      return word.join ? word.text : ` ${word.text}`;
    })
    .join("")
    .trim();
}
