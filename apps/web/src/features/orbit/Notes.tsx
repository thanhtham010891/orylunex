import { lineNow } from "./lineNow";
import type { Note } from "./types";

interface Props {
  id?: string;
  title: string;
  notes: Note[];
  /** The text they are about, and the one in the field now: a line may have moved since. */
  about: string;
  now: string;
  wrong?: boolean;
  /** Puts the cursor on a line of the text. */
  goTo: (line: number) => void;
}

/** What is wrong with the configuration, or could be better, each with the way to its line. */
export function Notes({ id, title, notes, about, now, wrong = false, goTo }: Props) {
  if (!notes.length) return null;
  const look = wrong ? "border-danger/30 bg-danger-soft" : "border-line bg-surface-2";
  return (
    <div id={id} role={wrong ? "alert" : undefined} className={`rounded-lg border px-3 py-2.5 text-[13px] ${look}`}>
      <p className={`mb-1.5 font-medium ${wrong ? "text-danger" : "text-fg"}`}>{title}</p>
      <ul className="grid gap-1.5">
        {notes.map((note, i) => {
          const line = note.line === null ? null : lineNow(about, now, note.line);
          return (
            <li key={i} className="min-w-0 break-words text-fg-2">
              {line !== null && (
                <>
                  <button
                    type="button"
                    className="cursor-pointer font-medium text-primary hover:underline"
                    onClick={() => goTo(line)}
                  >
                    Line {line}
                  </button>{" "}
                </>
              )}
              {note.line !== null && line === null && <span className="text-muted">Changed since: </span>}
              {note.key && <code className="font-mono text-xs font-semibold text-fg">{note.key}</code>} {note.text}
            </li>
          );
        })}
      </ul>
    </div>
  );
}
