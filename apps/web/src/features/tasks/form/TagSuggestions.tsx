import type { RefObject } from "react";
import { parseTags, plural } from "../../../shared/lib/format";
import type { TagCount } from "../types";

/** Tags offered at a time, the most used first. */
const OFFERED = 8;

interface Props {
  /** The tags typed so far, separated by commas, e.g. "work, ur". */
  text: string;
  /** The tags that may be offered, the most used first. */
  offer: TagCount[];
  label: string;
  /** Also offer tags before one is being typed. */
  whenEmpty?: boolean;
  /** The field typed in: it keeps the focus after a click. */
  input: RefObject<HTMLInputElement | null>;
  onChange: (text: string) => void;
}

/**
 * The tags that start like the one being typed, not typed already: one click (or Enter on it) completes it, so the same
 * tag is not written two ways.
 */
export function TagSuggestions({ text, offer, label, whenEmpty = false, input, onChange }: Props) {
  const parts = text.split(",");
  const typing = (parts.at(-1) ?? "").trim().toLowerCase().normalize("NFC");
  const typed = parseTags(text);
  const offered =
    typing || whenEmpty
      ? offer.filter((t) => t.name.startsWith(typing) && !typed.includes(t.name)).slice(0, OFFERED)
      : [];
  if (offered.length === 0) return null;

  function complete(name: string) {
    const before = parts
      .slice(0, -1)
      .map((p) => p.trim())
      .filter(Boolean);
    onChange(`${[...before, name].join(", ")}, `);
    input.current?.focus();
  }

  return (
    <div role="group" aria-label={label} className="flex flex-wrap gap-1.5">
      {offered.map((t) => (
        <button
          key={t.name}
          type="button"
          aria-label={`Add the tag ${t.name}, on ${plural(t.tasks, "task")}`}
          className="chip cursor-pointer gap-1 text-fg-2 hover:border-primary/40 hover:text-primary"
          onClick={() => complete(t.name)}
        >
          <span>
            <span className="text-muted">#</span>
            {t.name}
          </span>
          <span className="text-muted tabular-nums">{t.tasks}</span>
        </button>
      ))}
    </div>
  );
}
