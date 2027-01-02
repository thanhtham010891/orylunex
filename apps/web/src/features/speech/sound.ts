import { type Samples, SAMPLES_A_SECOND } from "./engine";
import { SpeechProblem } from "./problem";

export const MAX_MINUTES = 30;
const TOO_LONG = `This recording is longer than ${MAX_MINUTES} minutes. Cut it into shorter ones first.`;

/** Bytes of half an hour of sound at 128 kbit/s, more than people speak into a browser with. */
const LARGE = 30_000_000;
const ANSWER_WITHIN = 5_000;
/** Seconds no recording has: asked to go there, a browser goes to the end and learns where that is. */
const FAR = 1e9;

/** How long a recording is, in seconds; NaN when the browser cannot tell. Read first: a long one, unpacked, would take
 * all the memory of the tab. */
function lengthOf(sound: Blob): Promise<number> {
  const player = new Audio();
  const address = URL.createObjectURL(sound);
  return new Promise<number>((tell) => {
    const known = () => {
      if (Number.isFinite(player.duration)) tell(player.duration);
    };
    player.onloadedmetadata = () => {
      known();
      // A browser recorded it, and did not write down how long it is.
      if (player.duration === Infinity) player.currentTime = FAR;
    };
    player.ondurationchange = known;
    player.onerror = () => tell(NaN);
    setTimeout(() => tell(NaN), ANSWER_WITHIN);
    player.preload = "metadata";
    player.src = address;
  }).finally(() => {
    player.removeAttribute("src");
    URL.revokeObjectURL(address);
  });
}

/** The samples of a recording, as the recognizer takes them. */
export async function samplesOf(sound: Blob, signal: AbortSignal): Promise<Samples> {
  const seconds = await lengthOf(sound);
  signal.throwIfAborted();
  if (seconds > MAX_MINUTES * 60 || (Number.isNaN(seconds) && sound.size > LARGE)) throw new SpeechProblem(TOO_LONG);
  let decoded: AudioBuffer;
  try {
    decoded = await new OfflineAudioContext(1, 1, SAMPLES_A_SECOND).decodeAudioData(await sound.arrayBuffer());
  } catch {
    throw new SpeechProblem("This browser cannot read this recording. Try another browser, or an MP3 file.");
  }
  signal.throwIfAborted();
  if (decoded.duration > MAX_MINUTES * 60) throw new SpeechProblem(TOO_LONG);
  const samples = new Float32Array(decoded.length);
  for (let c = 0; c < decoded.numberOfChannels; c++) {
    const channel = decoded.getChannelData(c);
    for (let i = 0; i < samples.length; i++)
      samples[i] = (samples[i] ?? 0) + (channel[i] ?? 0) / decoded.numberOfChannels;
  }
  return samples;
}
