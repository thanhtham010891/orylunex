import { useId, useState } from "react";
import { describeError } from "../../shared/api/errors";
import { blockingError } from "../../shared/api/refresh";
import { BeforeAfter, Version } from "../../shared/ui/BeforeAfter";
import { useOldDescription } from "./api";
import type { Project } from "./types";

/** What an old description needs to be put back: `null` while the description is being edited. */
export type Restore = ((text: string) => void) | null;

interface Props {
  project: Project;
  /** The change of the description that replaced it. */
  event: number;
  restore: Restore;
}

/** Opens what one change of the description replaced, the lines it changed marked, with a button to put it back. */
export function OldDescription(props: Props) {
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
      <div id={id}>{open && <Texts {...props} />}</div>
    </>
  );
}

function Texts({ project, event, restore }: Props) {
  const { data, error, refetch, isFetching } = useOldDescription(project.id, event);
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
  const { before, after } = data;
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
      {before !== project.description && (
        <div className="flex flex-wrap items-center gap-2">
          <button
            type="button"
            className="btn btn-sm"
            disabled={restore === null}
            aria-describedby={restore === null ? why : undefined}
            onClick={() => restore?.(before)}
          >
            Restore the old text
          </button>
          {restore === null && (
            <span id={why} className="text-xs text-muted">
              Save or cancel your edit of the description first.
            </span>
          )}
        </div>
      )}
    </div>
  );
}
