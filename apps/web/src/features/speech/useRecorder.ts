import { useEffect, useRef, useState } from "react";
import { LIMITS } from "../../shared/api/limits";
import { describeError } from "../../shared/api/errors";
import { fileLink } from "../../shared/lib/fileLinks";
import { nowMs } from "../../shared/lib/orgDate";
import { type Attachment, useAttachments, useUploads } from "../attachments";
import type { Speech } from "./api";
import { close, openMicrophone, record, type RecordingNow } from "./microphone";
import { SpeechProblem } from "./problem";
import { recognize } from "./recognizer";
import { TERMS } from "./terms";

export type RecorderState =
  | { step: "idle"; again?: boolean }
  /** The browser may be asking the person whether it may. */
  | { step: "asking" }
  | { step: "recording"; since: number }
  | { step: "saving" }
  /** It could not be attached to the task, and is nowhere else. */
  | { step: "unsaved"; sound: File }
  /** Attached, and being turned into text. */
  | { step: "reading"; share: number | null; text: string }
  | { step: "writing" };

const IDLE: RecorderState = { step: "idle", again: true };
const sentence = (error: unknown) => (error instanceof SpeechProblem ? error.sentence : describeError(error));
const aborted = () => {
  const made = new AbortController();
  made.abort();
  return made;
};

/** A second click on Stop lands on the button that takes its place: for this long it does nothing. */
const CLICKED_TWICE_MS = 700;

/** Rejects once `signal` is aborted. */
const whenAborted = (signal: AbortSignal) =>
  new Promise<never>((_, fail) => signal.addEventListener("abort", () => fail(signal.reason as Error), { once: true }));

/** Records for a comment on a task: attaches the recording, turns it into text, and writes both with `write`, once.
 * `problem` says what went wrong last. */
export function useRecorder({
  taskId,
  names,
  speech,
  write,
}: {
  taskId: number;
  names: string;
  speech: Speech;
  /** May wait for a good moment. */
  write: (paragraph: string) => Promise<void>;
}) {
  const { data: attachments = [] } = useAttachments(taskId);
  const { upload } = useUploads(taskId);
  // The newest: a recording takes minutes, and files come and go meanwhile.
  const latest = useRef(upload);
  useEffect(() => {
    latest.current = upload;
  });
  const [state, setState] = useState<RecorderState>({ step: "idle" });
  const [problem, setProblem] = useState("");
  const recording = useRef<RecordingNow>(null);
  /** Ends what is waited for now: the microphone, or the text. */
  const waiting = useRef(aborted());
  const gone = useRef(false);
  const readingSince = useRef(0);
  useEffect(() => {
    gone.current = false;
    return () => {
      gone.current = true;
      waiting.current.abort();
      recording.current?.discard();
    };
  }, []);

  async function start() {
    const { signal } = (waiting.current = new AbortController());
    if (attachments.length >= LIMITS.attachmentsPerTask)
      return setProblem(`A task can have at most ${LIMITS.attachmentsPerTask} attachments. Delete one first.`);
    setProblem("");
    setState({ step: "asking" });
    try {
      const microphone = await openMicrophone();
      if (signal.aborted) return close(microphone);
      recording.current = record(microphone, (sound, cut) => {
        if (cut && !gone.current) setProblem("The microphone stopped, so the recording ended.");
        void keep(sound);
      });
      setState({ step: "recording", since: nowMs() });
    } catch (error) {
      if (signal.aborted) return;
      setProblem(sentence(error));
      setState(IDLE);
    }
  }

  /** Attaches the recording to the task, then reads it. */
  async function keep(sound: File) {
    if (gone.current) return;
    if (!sound.size) {
      setProblem("Nothing was recorded.");
      return setState(IDLE);
    }
    setState({ step: "saving" });
    const [file] = await latest.current([sound]);
    if (gone.current) return;
    if (!file) return setState({ step: "unsaved", sound });
    const text = await read(sound);
    if (gone.current) return;
    setState({ step: "writing" });
    await write(paragraphs(file, text));
    if (!gone.current) setState(IDLE);
  }

  /** The text of the recording; what there is of it when it is stopped or fails. */
  async function read(sound: File): Promise<string> {
    const { signal } = (waiting.current = new AbortController());
    let text = "";
    readingSince.current = nowMs();
    const tell = (share: number | null, soFar: string) => {
      if (signal.aborted) return;
      text = soFar;
      setState({ step: "reading", share, text });
    };
    tell(null, "");
    try {
      const reading = recognize({
        sound,
        languages: speech.languages,
        files: speech,
        hints: { names, terms: TERMS },
        signal,
        tell,
      });
      const done = await Promise.race([reading, whenAborted(signal)]);
      if (!done.text) setProblem("No speech was found in this recording.");
      return done.text;
    } catch (error) {
      if (!signal.aborted) setProblem(sentence(error));
      return text;
    }
  }

  return {
    state,
    problem,
    start: () => void start(),
    /** Ends the recording and keeps it, or the reading and keeps what there is. */
    stop: () => {
      if (state.step === "recording") recording.current?.stop();
      else if (nowMs() - readingSince.current > CLICKED_TWICE_MS) waiting.current.abort();
    },
    /** Forgets what is recorded. */
    discard: () => {
      waiting.current.abort();
      recording.current?.discard();
      setState(IDLE);
    },
    tryAgain: () => state.step === "unsaved" && void keep(state.sound),
  };
}

const paragraphs = ({ id, filename }: Attachment, text: string) =>
  [fileLink({ id, name: filename, image: false }), text].filter(Boolean).join("\n\n");
