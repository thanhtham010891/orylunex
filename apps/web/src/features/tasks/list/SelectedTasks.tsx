import { lazy, Suspense, useEffect } from "react";
import { takesKeys } from "../../../shared/lib/keys";
import type { Task } from "../types";

// The bar of the selected tasks is not part of the first visit: it loads when Select is pressed.
const loadBulkBar = () => import("./BulkBar");
const BulkBar = lazy(() => loadBulkBar().then((m) => ({ default: m.BulkBar })));

/** Select, to show a box on each task, and Cancel (or Escape, unless typing or in a dialog), to hide them. */
export function SelectToggle({
  selecting,
  onStart,
  onStop,
}: {
  selecting: boolean;
  onStart: () => void;
  onStop: () => void;
}) {
  useEffect(() => {
    if (!selecting) return;
    function onKey(event: KeyboardEvent) {
      if (event.key !== "Escape" || takesKeys(event.target) || document.querySelector("dialog[open]")) return;
      onStop();
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [selecting, onStop]);

  // The name says what a press does; a pressed state as well would be read as "Cancel, pressed".
  return (
    <button
      type="button"
      className="rounded px-1.5 py-0.5 text-xs font-medium text-fg-2 hover:bg-surface-3 hover:text-fg"
      onClick={() => {
        if (selecting) return onStop();
        void loadBulkBar();
        onStart();
      }}
    >
      {selecting ? "Cancel" : "Select"}
    </button>
  );
}

/** The bar of the selected tasks, once there are some, and room under the page so it hides none of them. */
export function SelectedTasks({
  tasks,
  left,
  home,
  onClear,
}: {
  tasks: Task[];
  left: number;
  home: boolean;
  onClear: () => void;
}) {
  if (tasks.length === 0) return null;
  return (
    <Suspense fallback={null}>
      <div aria-hidden className="h-28" />
      <BulkBar tasks={tasks} left={left} home={home} onClear={onClear} onTrashed={onClear} />
    </Suspense>
  );
}
