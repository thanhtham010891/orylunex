import { useEffect, useState } from "react";
import { useNavigate } from "react-router";
import { useLoadedTask } from "../api";
import type { Task } from "../types";
import { useTaskActions } from "../useTaskActions";
import { takesKeys } from "../../../shared/lib/keys";

/** The title link of each row, or card: what j and k move the focus to. */
const ROW_LINK = "li[data-id] a[data-row-link]";

export const rowLinks = (within: ParentNode = document) =>
  [...within.querySelectorAll<HTMLElement>(`[data-list-keys] ${ROW_LINK}`)].filter(
    (link) => within === document || link.closest("section") === within,
  );

/** Whether a key is for the list: not one typed, held with another, or for a dialog. */
export const isListKey = (event: KeyboardEvent) =>
  !(event.defaultPrevented || event.ctrlKey || event.metaKey || event.altKey) &&
  !takesKeys(event.target) &&
  !document.querySelector("dialog[open]");

/**
 * Call before an action that can take a task out of the list (a filter by status); call what it returns once the
 * action is done. If the focus was lost with the task's row, it goes to the row now in its place.
 */
export function keepListFocus(from: Element | null | undefined) {
  const row = from?.closest("li");
  const at = rowLinks().findIndex((link) => link.closest("li") === row);
  return () =>
    requestAnimationFrame(() => {
      if (at < 0 || document.activeElement !== document.body) return;
      const now = rowLinks();
      now[Math.min(at, now.length - 1)]?.focus();
    });
}

/**
 * When a refresh takes the row with the focus out of its list (an agent finished the task), the focus goes to the row
 * now in its place, instead of being lost with it.
 */
function useKeptFocus() {
  useEffect(() => {
    let held: { row: Element; list: Element; at: number } | null = null;
    const observer = new MutationObserver(() => {
      if (!held) return;
      const links = rowLinks().filter((link) => held?.list.contains(link));
      if (held.row.isConnected) held.at = links.findIndex((link) => link.closest("li") === held?.row);
      else if (document.activeElement === document.body)
        (links[Math.min(held.at, links.length - 1)] ?? rowLinks()[0])?.focus();
    });
    function hold(row: Element | null | undefined) {
      observer.disconnect();
      const list = row?.closest("[data-list-keys]") && row.parentElement;
      held = row && list ? { row, list, at: [...list.children].indexOf(row) } : null;
      if (list) observer.observe(list, { childList: true });
    }
    const onFocus = () => hold(document.activeElement?.closest("li[data-id]"));
    // Nothing has the focus and the row is still there: the person left it.
    const onBlur = () =>
      requestAnimationFrame(() => {
        if (held?.row.isConnected && document.activeElement === document.body) hold(null);
      });
    document.addEventListener("focusin", onFocus);
    document.addEventListener("focusout", onBlur);
    return () => {
      observer.disconnect();
      document.removeEventListener("focusin", onFocus);
      document.removeEventListener("focusout", onBlur);
    };
  }, []);
}

/**
 * Keys of the task list and the board: j and k move to the next and
 * previous task (h and l to another column: useColumnKeys), x marks the task with the focus done (or open
 * again), e edits it, Delete or Backspace asks to move it to the trash. While tasks are being selected (`onSelect`),
 * x selects the task instead. Off while typing, while a dialog is open, and with Ctrl, Cmd or Alt. Returns the task
 * waiting for that question.
 */
export function useListKeys(onSelect?: (id: number) => void) {
  const navigate = useNavigate();
  const { toggleDone } = useTaskActions();
  const loaded = useLoadedTask();
  const [trashing, setTrashing] = useState<Task | null>(null);
  useKeptFocus();

  useEffect(() => {
    function onKey(event: KeyboardEvent) {
      if (!isListKey(event)) return;
      const links = rowLinks();
      const at = links.findIndex((link) => link.closest("li")?.contains(document.activeElement));
      if (event.key === "j" || event.key === "k") {
        if (!links.length) return;
        event.preventDefault();
        const next = at < 0 ? 0 : Math.min(Math.max(at + (event.key === "j" ? 1 : -1), 0), links.length - 1);
        links[next]?.focus();
        return;
      }
      const task = loaded(Number(links[at]?.closest("li")?.dataset.id));
      if (!task || event.repeat) return;
      if (event.key === "x" && onSelect) {
        event.preventDefault();
        onSelect(task.id);
      } else if (event.key === "x") {
        event.preventDefault();
        void toggleDone(task).then(keepListFocus(links[at]));
      } else if (event.key === "e") {
        event.preventDefault();
        void navigate(`/tasks/${task.id}/edit`);
      } else if ((event.key === "Delete" || event.key === "Backspace") && !task.schedule) {
        // A run is skipped, not deleted: its schedule makes it.
        event.preventDefault();
        setTrashing(task);
      }
    }
    document.addEventListener("keydown", onKey);
    return () => document.removeEventListener("keydown", onKey);
  }, [loaded, navigate, toggleDone, onSelect]);

  return { trashing, stopTrashing: () => setTrashing(null) };
}
