import { describe, expect, it } from "vitest";
import { languageOf, type Recording, SAMPLES_A_SECOND, textOf, type Tinyasr, written } from "./engine";

const SECOND = SAMPLES_A_SECOND;

/** A recognizer that hears one word in each part it is given. `refuses` is the step that fails. */
function fake(refuses?: "load" | "language", spoken: string[] = []) {
  const memory = new WebAssembly.Memory({ initial: 64 });
  const bytes = () => new Uint8Array(memory.buffer);
  const text = (at: number) => new TextDecoder().decode(bytes().slice(at, bytes().indexOf(0, at)));
  const write = (at: number, value: string) => bytes().set(new TextEncoder().encode(`${value}\0`), at);
  let free = 8;
  let pushed = 0;
  const waiting: string[] = [];
  const seen = {
    beam: 0,
    model: [0],
    language: "",
    names: "",
    terms: "",
    parts: [] as number[],
    firsts: [0],
    finished: false,
  };
  const alloc = (size: number) => {
    const at = free;
    free += Math.ceil(size / 8) * 8;
    return at;
  };
  const asr: Tinyasr = {
    memory,
    tinyasr_alloc: alloc,
    tinyasr_dealloc: () => undefined,
    tinyasr_load: (model, size, _detector, _dSize, error) => {
      seen.model = [...bytes().slice(model, model + size)];
      if (refuses === "load") write(error, "not a model");
      return refuses === "load" ? 0 : 1;
    },
    tinyasr_file_new: (_models, language, beam, error) => {
      seen.beam = beam;
      seen.language = text(language);
      if (refuses === "language") write(error, "no such language");
      return refuses === "language" ? 0 : 2;
    },
    tinyasr_file_set_context: (_file, names, _about, terms) => {
      seen.names = text(names);
      seen.terms = text(terms);
    },
    tinyasr_file_push: (_file, samples, count) => {
      seen.firsts.push(new Float32Array(memory.buffer, samples, 1)[0] ?? 0);
      seen.parts.push(count);
      const start = pushed / SECOND;
      pushed += count;
      waiting.push(JSON.stringify([{ text: `w${seen.parts.length}`, start, end: pushed / SECOND }]));
    },
    tinyasr_file_finish: () => {
      seen.finished = true;
    },
    tinyasr_file_next: () => {
      const next = waiting.shift();
      if (next === undefined) return 0;
      const at = alloc(next.length + 1);
      write(at, next);
      return at;
    },
    tinyasr_file_position: () => pushed / SECOND,
    tinylid_load: () => (refuses === "load" ? 0 : 3),
    tinylid_set_vad: () => 0,
    tinylid_detect: (_finder, _samples, count, languages, found) => {
      seen.parts.push(count);
      seen.language = text(languages);
      const code = spoken.shift();
      if (!code) return 0;
      write(found, code);
      return 1;
    },
    tinylid_free: () => undefined,
  };
  return { asr, seen };
}

const recording = (seconds: number): Recording => ({
  model: new Uint8Array([1, 2, 3]),
  detector: new Uint8Array([4]),
  samples: new Float32Array(seconds * SECOND).fill(0.5),
  language: "vi",
  hints: { names: "Dự án\0 một", terms: "merge" },
});

describe("textOf", () => {
  it("gives the recognizer the whole recording in parts, and tells how much is done", () => {
    const { asr, seen } = fake();
    const shares: number[] = [];
    const texts: string[] = [];
    const tell = (share: number, text: string) => void (shares.push(share), texts.push(text));
    expect(textOf(asr, recording(12), tell)).toBe("w1 w2 w3");
    expect(texts.at(-1)).toBe("w1 w2 w3");
    expect(texts.every((text, i) => text.startsWith(texts[i - 1] ?? ""))).toBe(true);
    expect(seen.parts).toEqual([5 * SECOND, 5 * SECOND, 2 * SECOND]);
    expect(seen.firsts.slice(1)).toEqual([0.5, 0.5, 0.5]);
    expect(shares).toEqual([5 / 12, 10 / 12, 1, 1]);
    expect(seen).toMatchObject({
      model: [1, 2, 3],
      language: "vi",
      names: "Dự án một",
      terms: "merge",
      finished: true,
    });
  });

  it("says why it cannot start", () => {
    expect(() => textOf(fake("load").asr, recording(1), () => undefined)).toThrow("not a model");
    expect(() => textOf(fake("language").asr, recording(1), () => undefined)).toThrow("no such language");
  });
});

describe("languageOf", () => {
  const spoken = (seconds: number) => ({
    finder: new Uint8Array([1]),
    detector: new Uint8Array([2]),
    samples: new Float32Array(seconds * SECOND),
    languages: ["en", "vi"],
  });

  it("takes the first minute in which somebody speaks", () => {
    const { asr, seen } = fake(undefined, ["", "vi", "en"]);
    expect(languageOf(asr, spoken(150))).toBe("vi");
    expect(seen.parts).toEqual([60 * SECOND, 60 * SECOND]);
    expect(seen.language).toBe("en,vi");
  });

  it("finds none when nobody speaks, and says when it cannot start", () => {
    const { asr, seen } = fake();
    expect(languageOf(asr, spoken(90))).toBe("");
    expect(seen.parts).toEqual([60 * SECOND, 30 * SECOND]);
    expect(() => languageOf(fake("load").asr, spoken(1))).toThrow("cannot be read");
  });
});

it("writes words with spaces, and a new line after a long silence", () => {
  const words = [
    { text: "Chào", start: 0, end: 0.5 },
    { text: "anh", start: 0.6, end: 1 },
    { text: ".", start: 1, end: 1, join: true },
    { text: "Họp", start: 2.5, end: 3 },
  ];
  expect(written(words)).toBe("Chào anh.\nHọp");
  expect(written([])).toBe("");
});
