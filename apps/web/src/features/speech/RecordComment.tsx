import { useEffect, useEffectEvent, useState } from "react";
import { focusIfLost } from "../../shared/lib/focus";
import { nowMs } from "../../shared/lib/orgDate";
import { ConfirmDialog } from "../../shared/ui/ConfirmDialog";
import { Icon } from "../../shared/ui/Icon";
import { useUnsavedGuard } from "../../shared/ui/useUnsavedGuard";
import { type Speech, useInstalledSpeech } from "./api";
import { Reading } from "./Reading";
import { type RecorderState, useRecorder } from "./useRecorder";

const MAX_MINUTES = 10;
/** A recording longer than this is thrown away only after a question. */
const ASKS_AFTER_MS = 10_000;

/** What a screen reader says at each step. */
const SAID: Record<RecorderState["step"], string> = {
  idle: "",
  asking: "Waiting for the microphone",
  recording: "Recording",
  saving: "Saving the recording",
  unsaved: "The recording is not saved",
  reading: "Turning the recording into text",
  writing: "",
};

interface Props {
  taskId: number;
  /** What a recording may speak of: the project and the task. */
  names: string;
  /** Writes into the comment, where its caret is, once nobody is typing there. */
  write: (paragraph: string) => Promise<void>;
  /** Told whether something is on its way into the comment. Must be stable. */
  onBusy: (busy: boolean) => void;
}

/** Records a comment: the recording is attached to the task, then named in the comment above its text, which the person
 * corrects and sends. Nothing is shown while speech is off. */
export function RecordComment(props: Props) {
  const speech = useInstalledSpeech();
  return speech ? <Recorder {...props} speech={speech} /> : null;
}

const clock = (ms: number) => {
  const seconds = Math.floor(ms / 1000);
  return `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;
};

/** How long it has been recorded; `onEnd` once that is as long as it may be. */
function Elapsed({ since, onEnd }: { since: number; onEnd: () => void }) {
  const [elapsed, setElapsed] = useState(0);
  const tick = useEffectEvent(() => {
    const now = nowMs() - since;
    setElapsed(now);
    if (now >= MAX_MINUTES * 60_000) onEnd();
  });
  useEffect(() => {
    const timer = setInterval(() => tick(), 250);
    return () => clearInterval(timer);
  }, []);
  return (
    <span className="tabular-nums">
      {clock(elapsed)} <span className="text-muted">of {MAX_MINUTES}:00</span>
    </span>
  );
}

function saveHere(sound: File) {
  const link = document.createElement("a");
  link.href = URL.createObjectURL(sound);
  link.download = sound.name;
  link.click();
}

function Recorder({ taskId, names, write, onBusy, speech }: Props & { speech: Speech }) {
  const { state, problem, start, stop, discard, tryAgain } = useRecorder({ taskId, names, speech, write });
  /** The recording the question is about: it is over with it. */
  const [asks, setAsks] = useState<RecorderState | null>(null);
  const busy = state.step !== "idle";
  useEffect(() => {
    onBusy(busy);
    return () => onBusy(false);
  }, [busy, onBusy]);
  const guard = useUnsavedGuard(busy && state.step !== "asking", "Your recording is not in a comment yet.");
  const askToDiscard = (
    <button
      type="button"
      className="btn btn-sm btn-quiet-danger"
      onClick={() => (state.step === "recording" && nowMs() - state.since < ASKS_AFTER_MS ? discard() : setAsks(state))}
    >
      Discard
    </button>
  );

  return (
    <div className={`text-[13px] ${busy || problem ? "grid w-full gap-2" : "mr-auto"}`}>
      <p role="status" className="sr-only">
        {SAID[state.step]}
      </p>
      {problem && (
        <p role="alert" className="text-danger">
          {problem}
        </p>
      )}
      {state.step === "idle" && (
        <button
          type="button"
          ref={state.again ? focusIfLost : undefined}
          className="btn btn-sm justify-self-start"
          title="Record a comment: it is attached, and turned into text to correct"
          onClick={start}
        >
          <Icon name="mic" className="size-3.5" />
          Record
        </button>
      )}
      {state.step === "asking" && (
        <div className="flex items-center gap-3">
          <span className="flex-1">Allow the microphone in your browser…</span>
          <button type="button" ref={focusIfLost} className="btn btn-sm" onClick={discard}>
            Cancel
          </button>
        </div>
      )}
      {state.step === "recording" && (
        <div className="flex items-center gap-2">
          <span aria-hidden className="size-2.5 animate-pulse rounded-full bg-danger" />
          <span className="flex-1">
            <Elapsed since={state.since} onEnd={stop} />
          </span>
          {askToDiscard}
          <button type="button" ref={focusIfLost} className="btn btn-sm btn-primary" onClick={stop}>
            Stop
          </button>
        </div>
      )}
      {state.step === "saving" && <p className="text-fg-2">Saving the recording…</p>}
      {state.step === "unsaved" && (
        <div className="flex flex-wrap items-center gap-2">
          <span className="flex-1">The recording is not saved.</span>
          {askToDiscard}
          <button type="button" className="btn btn-sm" onClick={() => saveHere(state.sound)}>
            Download
          </button>
          <button type="button" ref={focusIfLost} className="btn btn-sm btn-primary" onClick={tryAgain}>
            Try again
          </button>
        </div>
      )}
      {state.step === "reading" && (
        <Reading
          share={state.share}
          text={state.text}
          loads={Math.max(...speech.languages.map(({ size }) => size))}
          onStop={stop}
        />
      )}
      {guard}
      <ConfirmDialog
        open={asks === state}
        title="Discard this recording?"
        message="What you said will be lost."
        confirmText="Discard"
        onConfirm={() => {
          setAsks(null);
          discard();
        }}
        onCancel={() => setAsks(null)}
      />
    </div>
  );
}
