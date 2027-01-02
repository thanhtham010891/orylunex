import { browserTimeZone, dateIn, timeIn } from "../../shared/lib/orgDate";
import { SpeechProblem } from "./problem";

/** What a browser records in, the best first: the first plays everywhere. With each of them the recording says how long
 * it is, which the WebM of Firefox does not. */
const KINDS = [
  ["audio/mp4;codecs=mp4a.40.2", "m4a"],
  ["audio/ogg;codecs=opus", "ogg"],
  ["audio/webm;codecs=opus", "webm"],
  ["audio/mp4", "m4a"],
] as const;
/** Clear for speech: 10 minutes are about 5 MB. */
const BITS_A_SECOND = 64_000;

const REFUSED: Record<string, string> = {
  NotAllowedError: "This browser does not let Orylunex use the microphone. Allow it in the settings of the site.",
  NotFoundError: "No microphone was found.",
  NotReadableError: "The microphone cannot be used. Another program may be using it.",
};

/** Opens the microphone, for which the browser may ask the person first. */
export async function openMicrophone(): Promise<MediaStream> {
  if (!window.isSecureContext)
    throw new SpeechProblem("A browser records only at an address with https, or on the computer Orylunex runs on.");
  if (!("mediaDevices" in navigator) || typeof MediaRecorder === "undefined")
    throw new SpeechProblem("This browser cannot record.");
  try {
    return await navigator.mediaDevices.getUserMedia({ audio: true });
  } catch (error) {
    throw new SpeechProblem((error instanceof DOMException && REFUSED[error.name]) || "The microphone cannot be used.");
  }
}

/** "recording-2027-01-02-0930": when it was made, by the clock of who made it. */
const nameNow = () => `recording-${dateIn(browserTimeZone())}-${timeIn(browserTimeZone()).replace(":", "")}`;

export interface RecordingNow {
  /** Ends it, and hands over what was recorded. */
  stop: () => void;
  /** Ends it, and forgets what was recorded. */
  discard: () => void;
}

/** How long the microphone may be silenced, as by a call on a phone, before the recording ends. */
const SILENCED_FOR_MS = 3_000;

/** Keeps the screen on, where the browser can: a phone that locks itself stops recording. Returns what ends that. */
function keepScreenOn(): () => void {
  const lock = "wakeLock" in navigator ? navigator.wakeLock.request("screen").catch(() => null) : null;
  return () => void lock?.then((held) => held?.release());
}

/** Records what the microphone hears, and closes it in the end. `done` gets the file once it is stopped, an empty one
 * when nothing was heard at all. `cut`: it was not stopped here, the microphone is gone or was silenced. */
export function record(microphone: MediaStream, done: (sound: File, cut: boolean) => void): RecordingNow {
  try {
    return recordFrom(microphone, done);
  } catch (error) {
    close(microphone);
    throw error;
  }
}

export const close = (microphone: MediaStream) => microphone.getTracks().forEach((track) => track.stop());

function recordFrom(microphone: MediaStream, done: (sound: File, cut: boolean) => void): RecordingNow {
  const kind = KINDS.find(([type]) => MediaRecorder.isTypeSupported(type));
  const recorder = new MediaRecorder(microphone, { mimeType: kind?.[0], audioBitsPerSecond: BITS_A_SECOND });
  const parts: Blob[] = [];
  const name = nameNow();
  let wanted = true;
  let cut = true;
  let silenced: ReturnType<typeof setTimeout> | undefined;
  recorder.ondataavailable = ({ data }) => parts.push(data);
  recorder.onstop = () => {
    clearTimeout(silenced);
    letSleep();
    close(microphone);
    if (wanted) done(new File(parts, `${name}.${kind?.[1] ?? "webm"}`, { type: recorder.mimeType }), cut);
  };
  const end = () => {
    if (recorder.state !== "inactive") recorder.stop();
  };
  for (const track of microphone.getTracks()) {
    track.onmute = () => {
      silenced = setTimeout(end, SILENCED_FOR_MS);
    };
    track.onunmute = () => clearTimeout(silenced);
  }
  recorder.start();
  const letSleep = keepScreenOn();
  return {
    stop: () => {
      cut = false;
      end();
    },
    discard: () => {
      wanted = false;
      end();
    },
  };
}
