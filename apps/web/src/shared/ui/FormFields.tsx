import { type ReactNode, useState } from "react";

/** From this share of its limit on, a field counts its characters: below, the count is noise. */
const COUNT_FROM = 0.8;

/**
 * A labelled field. Its hint shows under it once it has had the focus, and stays: a hint that went at blur moved what
 * is below while it was being clicked, and one kept unseen in its place left gaps. `showHint` shows it at once (a
 * locked field, which takes no focus, or a hint to read before), and so does a touch screen. The counter shows near
 * the limit; an error always.
 */
export function Field({
  id,
  label,
  required,
  error,
  hint,
  counter,
  showHint = false,
  children,
}: {
  id: string;
  label: string;
  required?: boolean;
  error?: string;
  hint?: ReactNode;
  counter?: { value: string; max: number };
  showHint?: boolean;
  children: ReactNode;
}) {
  const counted = counter && counter.value.length >= counter.max * COUNT_FROM;
  const [focused, setFocused] = useState(false);
  const hinted = !!hint && (showHint || focused || window.matchMedia("(pointer: coarse)").matches);
  return (
    <div className="flex flex-col gap-1.5" onFocus={() => setFocused(true)}>
      <label htmlFor={id} className="label">
        {label}{" "}
        {required && (
          <span className="text-danger" aria-hidden="true">
            *
          </span>
        )}
      </label>
      {children}
      {(error || hinted || counted) && (
        <div className="flex justify-between gap-3">
          {error ? (
            <p id={`${id}-error`} className="field-error">
              {error}
            </p>
          ) : (
            <span className="hint">{hinted && hint}</span>
          )}
          {counted && (
            <span className={`hint shrink-0 ${counter.value.length > counter.max ? "text-danger" : ""}`}>
              {counter.value.length.toLocaleString("en-US")}/{counter.max.toLocaleString("en-US")}
            </span>
          )}
        </div>
      )}
    </div>
  );
}

export function FormActions({ children }: { children: ReactNode }) {
  return (
    <div className="-mx-6 -mb-6 flex justify-end gap-2 rounded-b-xl border-t border-line bg-surface-2/50 px-6 py-3">
      {children}
    </div>
  );
}

export function FormAlert({ message }: { message: string }) {
  if (!message) return null;
  return (
    <p
      role="alert"
      className="rounded-lg border border-danger/30 bg-danger-soft px-3 py-2.5 text-[13px] font-medium text-danger"
    >
      {message}
    </p>
  );
}
