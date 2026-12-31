import { CopyButton } from "../../shared/ui/CopyButton";

/** A command to run in a terminal. */
export function Command({ children }: { children: string }) {
  return (
    <div className="flex min-w-0 flex-wrap items-start justify-end gap-2">
      <code className="min-w-0 flex-1 basis-60 rounded-md border border-line bg-surface px-2.5 py-1.5 font-mono text-xs break-words whitespace-pre-wrap text-fg">
        {children}
      </code>
      <CopyButton text={children} />
    </div>
  );
}
