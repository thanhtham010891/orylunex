import { useEffect, useRef, useState } from "react";
import { Link } from "react-router";
import { describeError } from "../../shared/api/errors";
import { formatBytes } from "../../shared/lib/format";
import { focusIfLost } from "../../shared/lib/focus";
import { ConfirmDialog } from "../../shared/ui/ConfirmDialog";
import { Section } from "../../shared/ui/Feedback";
import { FormAlert } from "../../shared/ui/FormFields";
import { useUnsavedGuard } from "../../shared/ui/useUnsavedGuard";
import { type Attachment, fileHref, useAttachmentContent, useUploads } from "../attachments";
import { type Speech, useSpeech } from "./api";
import { SpeechProblem } from "./problem";
import { recognize } from "./recognizer";
import { SoFar } from "./SoFar";
import { TERMS } from "./terms";

/** `share`: how much is done, from 0 to 1; null while what it needs is loaded. A `written` text with one stopped there. */
type State =
  | { step: "asked"; again?: boolean }
  | { step: "running"; share: number | null; text: string }
  | { step: "written"; text: string; heard: string; share?: number }
  | { step: "saved"; file: Attachment };

/** What a screen reader says at each step. */
const SAID = {
  asked: "",
  running: "Turning the recording into text",
  written: "The text is ready",
  saved: "The text is saved",
};

/** Stopped: the text so far is kept, to correct and to save as a whole one. */
const stopped = (state: State): State =>
  state.step === "running" && state.text
    ? { step: "written", text: state.text, heard: "", share: state.share ?? 0 }
    : { step: "asked", again: true };

/** "talk.m4a" becomes "talk.txt". */
const textName = (name: string) => `${name.replace(/\.[^.]*$/, "")}.txt`;

interface Props {
  recording: Attachment;
  /** What the recording may speak of: the project and the task. */
  names: string;
}

/** Turns a recording of a task into text, to correct and to save as a file of the task, which agents can read. Nothing
 * is shown while speech is off. */
export function SpeechToText(props: Props) {
  const { data } = useSpeech();
  // Once it is there, it stays: it may hold a text that is not saved.
  const [speech, setSpeech] = useState<Speech>();
  if (data?.languages.length && data !== speech) setSpeech(data);
  return speech ? <Panel {...props} speech={speech} /> : null;
}

function Panel({ recording, names, speech }: Props & { speech: Speech }) {
  const { data: sound } = useAttachmentContent(recording);
  const { upload, uploading } = useUploads(recording.task_id);
  const [chosen, setChosen] = useState("");
  // None chosen: the one that is spoken is found.
  const languages = speech.languages.filter(({ code }) => !chosen || code === chosen);
  const [state, setState] = useState<State>({ step: "asked" });
  const [problem, setProblem] = useState("");
  const [discarding, setDiscarding] = useState(false);
  const running = useRef<AbortController>(null);
  useEffect(() => {
    return () => running.current?.abort();
  }, []);
  const largest = Math.max(...languages.map(({ size }) => size));
  const guard = useUnsavedGuard(
    state.step === "running" || state.step === "written",
    "The text of this recording is not saved.",
  );

  async function start(blob: Blob) {
    const stop = new AbortController();
    running.current = stop;
    setProblem("");
    setState({ step: "running", share: null, text: "" });
    try {
      const { text, language } = await recognize({
        sound: blob,
        languages,
        files: speech,
        hints: { names, terms: TERMS },
        signal: stop.signal,
        tell: (share, soFar) => !stop.signal.aborted && setState({ step: "running", share, text: soFar }),
      });
      if (stop.signal.aborted) return;
      if (!text) setProblem("No speech was found in this recording.");
      setState(
        text ? { step: "written", text, heard: chosen ? "" : (language?.name ?? "") } : { step: "asked", again: true },
      );
    } catch (error) {
      if (stop.signal.aborted) return;
      setProblem(error instanceof SpeechProblem ? error.sentence : describeError(error));
      setState(stopped);
    }
  }

  function cancel() {
    running.current?.abort();
    setState(stopped);
  }

  async function save(text: string) {
    const [file] = await upload([new File([`${text.trim()}\n`], textName(recording.filename), { type: "text/plain" })]);
    if (!file) return;
    setProblem("");
    setState({ step: "saved", file });
  }

  return (
    <div className="mt-4">
      <Section id="speech-heading" icon="message" title="Text of this recording">
        <div className="flex flex-col gap-3">
          <p role="status" className="sr-only">
            {state.step === "written" && state.share !== undefined
              ? "Stopped. The text so far is kept"
              : SAID[state.step]}
          </p>
          <FormAlert message={problem} />
          {state.step === "asked" && (
            <div className="flex flex-wrap items-center gap-2">
              {speech.languages.length > 1 && (
                <select
                  aria-label="Language spoken"
                  className="input w-auto"
                  value={chosen}
                  onChange={(e) => setChosen(e.target.value)}
                >
                  <option value="">Detect language</option>
                  {speech.languages.map(({ code, name }) => (
                    <option key={code} value={code}>
                      {name}
                    </option>
                  ))}
                </select>
              )}
              <button
                type="button"
                ref={state.again ? focusIfLost : undefined}
                className="btn btn-primary"
                disabled={!sound}
                onClick={() => sound && void start(sound)}
              >
                Turn into text
              </button>
            </div>
          )}
          {state.step === "running" && (
            <div className="flex items-center gap-3">
              <div className="min-w-0 flex-1 text-[13px] text-fg-2">
                {state.share === null ? (
                  <p>Getting ready… The first time, this loads about {formatBytes(largest)}.</p>
                ) : (
                  <>
                    <p>Turning into text… {Math.round(state.share * 100)}%</p>
                    <div
                      role="progressbar"
                      aria-label="Turning into text"
                      aria-valuemin={0}
                      aria-valuemax={100}
                      aria-valuenow={Math.round(state.share * 100)}
                      className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-surface-3"
                    >
                      <div className="h-full rounded-full bg-primary" style={{ width: `${state.share * 100}%` }} />
                    </div>
                  </>
                )}
              </div>
              <button type="button" ref={focusIfLost} className="btn" onClick={cancel}>
                {state.text ? "Stop" : "Cancel"}
              </button>
            </div>
          )}
          {state.step === "running" && state.text && <SoFar text={state.text} />}
          {state.step === "written" && (
            <>
              <textarea
                ref={focusIfLost}
                aria-label="Text of the recording"
                readOnly={!!uploading}
                className="input min-h-40 resize-y py-2 text-[15px]"
                rows={10}
                value={state.text}
                onChange={(e) => setState({ ...state, text: e.target.value })}
              />
              <p className="hint">
                {state.share !== undefined && `Stopped at ${Math.round(state.share * 100)}% of the recording. `}
                {speech.languages.length > 1 && state.heard && `Heard as ${state.heard}. `}Correct it, then save it as a
                text file of the task, which agents can read.
              </p>
              <div className="flex flex-wrap justify-end gap-2">
                <button type="button" className="btn" disabled={!!uploading} onClick={() => setDiscarding(true)}>
                  Discard
                </button>
                <button
                  type="button"
                  className="btn btn-primary"
                  disabled={!!uploading || !state.text.trim()}
                  onClick={() => void save(state.text)}
                >
                  Save as text file
                </button>
              </div>
            </>
          )}
          {state.step === "saved" && (
            <p ref={focusIfLost} tabIndex={-1} className="text-[13px] [overflow-wrap:anywhere] outline-none">
              Saved as{" "}
              <Link to={fileHref(state.file)} className="font-medium text-primary hover:underline">
                {state.file.filename}
              </Link>
            </p>
          )}
        </div>
        {guard}
        <ConfirmDialog
          open={discarding}
          title="Discard this text?"
          message="The text and your corrections will be lost. The recording stays."
          confirmText="Discard"
          onConfirm={() => {
            setDiscarding(false);
            setProblem("");
            setState({ step: "asked", again: true });
          }}
          onCancel={() => setDiscarding(false)}
        />
      </Section>
    </div>
  );
}
