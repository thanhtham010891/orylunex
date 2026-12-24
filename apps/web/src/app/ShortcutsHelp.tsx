import { useEffect, useRef } from "react";
import { MOD_KEY } from "./Shortcuts";

/* The list of the keys, shown by "?": not part of the first visit, loaded when first asked for. */

const SHORTCUTS = [
  [`${MOD_KEY} K`, "Find a task, a project or a page, and open it"],
  ["/", "Search the tasks of the list or the board"],
  ["n", "Add a task (in the project shown); on Milestones, a milestone"],
  ["j k", "Next or previous task of the list or the board"],
  ["h l", "Column before or after, on the board"],
  ["x", "Mark that task done, or open again; while selecting, select it"],
  ["e", "Edit that task"],
  ["Del", "Move that task to the trash (asks first)"],
  ["[", "Fold the sidebar to its icons, or unfold it"],
  ["?", "Show this list"],
] as const;

export function ShortcutsHelp({ onClose }: { onClose: () => void }) {
  const ref = useRef<HTMLDialogElement>(null);
  useEffect(() => {
    ref.current?.showModal();
  }, []);
  return (
    <dialog
      ref={ref}
      aria-labelledby="shortcuts-heading"
      onClose={onClose}
      className="m-auto w-[min(440px,calc(100vw-32px))] rounded-xl border border-line bg-surface p-5 text-fg shadow-lg"
    >
      <h2 id="shortcuts-heading" className="mb-3 text-base font-semibold">
        Keyboard shortcuts
      </h2>
      <dl className="divide-y divide-line text-[13px]">
        {SHORTCUTS.map(([key, does]) => (
          <div key={key} className="flex items-center gap-3 py-2">
            <dt className="w-12 shrink-0">
              <kbd className="grid h-6 w-fit min-w-7 place-items-center rounded-md px-1.5 border border-line bg-surface-2 text-xs font-medium">
                {key}
              </kbd>
            </dt>
            <dd className="text-fg-2">{does}</dd>
          </div>
        ))}
      </dl>
      <p className="mt-2 mb-4 text-xs text-muted">The single keys are off while you type.</p>
      <div className="flex justify-end">
        <button type="button" className="btn" onClick={() => ref.current?.close()}>
          Close
        </button>
      </div>
    </dialog>
  );
}
