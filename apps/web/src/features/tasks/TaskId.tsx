import { useToast } from "../../shared/ui/Toast";

/** The number of a task or a page, `#12`, the same in every project: a click copies it, to mention it somewhere else. */
export function TaskId({ id, className = "" }: { id: number; className?: string }) {
  const toast = useToast();
  return (
    <button
      type="button"
      title="Copy its number"
      aria-label={`Copy #${id}`}
      onClick={(event) => {
        event.preventDefault();
        const refused = () => toast(`Could not copy #${id}: the browser refused.`, { type: "error" });
        // Browsers offer the clipboard on https and on this computer only, not over plain http on a network.
        if (!navigator.clipboard) refused();
        else navigator.clipboard.writeText(`#${id}`).then(() => toast(`Copied #${id}`), refused);
      }}
      className={`relative z-[1] shrink-0 cursor-pointer font-mono text-muted tabular-nums hover:text-primary ${className}`}
    >
      #{id}
    </button>
  );
}
