import { focusIfLost } from "../../shared/lib/focus";
import { formatBytes } from "../../shared/lib/format";
import { SoFar } from "./SoFar";

interface Props {
  /** How much is done, from 0 to 1; null while what it needs is loaded. */
  share: number | null;
  text: string;
  /** Bytes that are loaded the first time. */
  loads: number;
  onStop: () => void;
}

/** A recording being turned into text: how far it is, and the text so far. */
export function Reading({ share, text, loads, onStop }: Props) {
  const percent = Math.round((share ?? 0) * 100);
  return (
    <>
      <div className="flex items-center gap-3">
        <div className="min-w-0 flex-1 text-[13px] text-fg-2">
          {share === null ? (
            <p>Getting ready… The first time, this loads about {formatBytes(loads)}.</p>
          ) : (
            <>
              <p>Turning into text… {percent}%</p>
              <div
                role="progressbar"
                aria-label="Turning into text"
                aria-valuemin={0}
                aria-valuemax={100}
                aria-valuenow={percent}
                className="mt-1.5 h-1.5 overflow-hidden rounded-full bg-surface-3"
              >
                <div className="h-full rounded-full bg-primary" style={{ width: `${share * 100}%` }} />
              </div>
            </>
          )}
        </div>
        <button type="button" ref={focusIfLost} className="btn" onClick={onStop}>
          {text ? "Stop" : "Cancel"}
        </button>
      </div>
      {text && <SoFar text={text} />}
    </>
  );
}
