import { type ReactNode, useId, useState } from "react";
import { describeError } from "../api/errors";
import { blockingError } from "../api/refresh";
import { BeforeAfter, Version } from "./BeforeAfter";

/** What an old text needs to be put back: `null` while the text is being edited. */
export type Restore = ((text: string) => void) | null;

/** In a history, what opens below a change of a text: `children` are read only then. */
export function WhatChanged({ children }: { children: ReactNode }) {
  const [open, setOpen] = useState(false);
  const id = useId();
  return (
    <>
      <button
        type="button"
        className="mt-0.5 block cursor-pointer text-xs font-medium text-primary hover:underline"
        aria-expanded={open}
        aria-controls={id}
        onClick={() => setOpen(!open)}
      >
        {open ? "Hide what changed" : "Show what changed"}
      </button>
      <div id={id}>{open && children}</div>
    </>
  );
}

/** What one change of a text replaced, the lines it changed marked, with a button to put it back. */
export function OldText({
  query: { data, error, refetch, isFetching },
  current,
  name,
  restore,
}: {
  query: {
    /** `after` null: it was not kept. `text`: what is put back, if it is not `before`. */
    data?: { before: string; after: string | null; text?: string };
    error: Error | null;
    refetch: () => unknown;
    isFetching: boolean;
  };
  /** The text now: the same needs no putting back. */
  current: string;
  /** What the text is, "description". */
  name: string;
  restore: Restore;
}) {
  const why = useId();
  const failed = blockingError(error, data);
  if (failed)
    return (
      <div className="mt-1.5 grid justify-items-start gap-2 text-[13px]">
        <p className="text-danger">Could not load the old text. {describeError(failed)}</p>
        <button type="button" className="btn btn-sm" disabled={isFetching} onClick={() => void refetch()}>
          Retry
        </button>
      </div>
    );
  if (!data) return <div className="skeleton mt-1.5 h-16" />;
  const { before, after, text = before } = data;
  return (
    <div className="mt-1.5 grid gap-2 text-[13px]">
      {after === null ? (
        <>
          <Version text={before} label="Before" />
          <p className="text-xs text-muted">The text after this change was not kept.</p>
        </>
      ) : (
        <BeforeAfter before={before} after={after} labels={["Before", "After"]} title="What changed" />
      )}
      {text !== current && (
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            className="btn btn-sm"
            disabled={restore === null}
            aria-describedby={restore === null ? why : undefined}
            onClick={() => restore?.(text)}
          >
            Restore the old text
          </button>
          {restore === null && (
            <span id={why} className="text-xs text-muted">
              Save or cancel your edit of the {name} first.
            </span>
          )}
        </div>
      )}
    </div>
  );
}
